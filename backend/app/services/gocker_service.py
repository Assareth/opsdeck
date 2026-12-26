"""Gocker PaaS integration service (replaces Coolify when Gocker is active)."""

from __future__ import annotations

import asyncio
import json
import re
import shlex
import time
from typing import Any

import httpx

from app.config import get_settings
from app.security import redact_secrets
from app.services import ssh_service
from app.services.system_monitor import is_demo_mode

_CACHE_TTL_S = 15.0
_APP_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_cache_lock = asyncio.Lock()
_cache_data: dict[str, Any] | None = None
_cache_at: float = 0.0


def invalidate_cache() -> None:
    global _cache_data, _cache_at
    _cache_data = None
    _cache_at = 0.0


def _headers(token: str) -> dict[str, str]:
    h = {"Accept": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


async def _fetch_via_ssh(token: str) -> dict[str, Any] | None:
    if ssh_service.resolve_ssh_connection_kwargs(None) is None:
        return None
    py = (
        "import json, sys, urllib.request\n"
        "token = sys.stdin.read().strip()\n"
        "h = {'Accept': 'application/json'}\n"
        "if token:\n"
        "    h['Authorization'] = 'Bearer ' + token\n"
        "def get(path):\n"
        "    return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000' + path, headers=h), timeout=3).read())\n"
        "hz = urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).read().decode().strip()\n"
        "apps = get('/api/v1/apps').get('items', []) if token else []\n"
        "drv = get('/api/v1/drivers').get('items', []) if token else []\n"
        "print(json.dumps({'hz': hz, 'apps': apps, 'drivers': drv}))\n"
    )
    rc, out, _ = await ssh_service.exec_ssh_command(
        f"python3 -c {shlex.quote(py)}", timeout=6.0, stdin_data=token
    )
    if rc == 0 and out.strip().startswith("{"):
        return json.loads(out)
    return None


async def _gocker_action_via_ssh(app_id: str, action: str, token: str) -> dict[str, Any]:
    if ssh_service.resolve_ssh_connection_kwargs(None) is None:
        raise RuntimeError("Gocker non raggiungibile via HTTP e profilo SSH non configurato")
    py = (
        "import json, sys, urllib.error, urllib.request\n"
        "token = sys.stdin.read().strip()\n"
        "app_id, action = sys.argv[1], sys.argv[2]\n"
        "req = urllib.request.Request(\n"
        "    f'http://127.0.0.1:8000/api/v1/apps/{app_id}/{action}',\n"
        "    data=b'{}', method='POST',\n"
        "    headers={'Authorization': 'Bearer ' + token, 'X-Gocker': '1', 'Content-Type': 'application/json'},\n"
        ")\n"
        "try:\n"
        "    with urllib.request.urlopen(req, timeout=15) as r:\n"
        "        print(json.dumps({'status': r.status, 'body': r.read().decode('utf-8', 'replace')[:200]}))\n"
        "except urllib.error.HTTPError as e:\n"
        "    print(json.dumps({'status': e.code, 'body': e.read().decode('utf-8', 'replace')[:200]}))\n"
    )
    rc, out, err = await ssh_service.exec_ssh_command(
        f"python3 -c {shlex.quote(py)} {shlex.quote(app_id)} {shlex.quote(action)}",
        timeout=18.0,
        stdin_data=token,
    )
    if rc != 0 or not out.strip().startswith("{"):
        raise RuntimeError(f"Gocker {action} via SSH fallito: {redact_secrets(err.strip()[:200])}")
    data = json.loads(out)
    if int(data.get("status") or 0) >= 400:
        raise RuntimeError(f"Gocker {action} HTTP {data.get('status')}: {redact_secrets(str(data.get('body') or '')[:200])}")
    invalidate_cache()
    return {"ok": True, "app_id": app_id, "action": action}


async def get_gocker_overview(force_refresh: bool = False) -> dict[str, Any]:
    global _cache_data, _cache_at
    settings = get_settings()
    base_url = settings.gocker_url.rstrip("/")
    public_url = settings.gocker_public_url.strip() or base_url

    if is_demo_mode():
        return {
            "mode": "demo",
            "connected": True,
            "endpoint": base_url,
            "public_url": public_url,
            "token_configured": True,
            "version": "v0.3.5",
            "drivers": [
                {"name": "docker", "available": True, "engine": "Docker", "version": "29.10.2"},
                {"name": "compose", "available": True, "engine": "Docker", "version": "29.10.2"},
                {"name": "process", "available": True, "engine": "This machine", "version": "linux/amd64"},
            ],
            "apps": [],
        }

    now = time.monotonic()
    async with _cache_lock:
        if not force_refresh and _cache_data is not None and (now - _cache_at) < _CACHE_TTL_S:
            return dict(_cache_data)

        token = settings.gocker_api_token.strip()
        try:
            apps_list: list[dict[str, Any]] = []
            drivers_list: list[dict[str, Any]] = []
            connected = False

            if base_url:
                try:
                    async with httpx.AsyncClient(timeout=2.0) as client:
                        hz = await client.get(f"{base_url}/healthz")
                        if hz.status_code == 200:
                            connected = True
                            if token:
                                apps_r, drv_r = await asyncio.gather(
                                    client.get(f"{base_url}/api/v1/apps", headers=_headers(token)),
                                    client.get(f"{base_url}/api/v1/drivers", headers=_headers(token)),
                                )
                                if apps_r.status_code == 200:
                                    apps_list = (apps_r.json() or {}).get("items", []) or []
                                if drv_r.status_code == 200:
                                    drivers_list = (drv_r.json() or {}).get("items", []) or []
                except Exception:
                    connected = False

            if not connected:
                ssh_res = await _fetch_via_ssh(token)
                if ssh_res and ssh_res.get("hz") == "ok":
                    connected = True
                    apps_list = ssh_res.get("apps", [])
                    drivers_list = ssh_res.get("drivers", [])

            if not connected:
                raise RuntimeError("Gocker non raggiungibile né via HTTP né via loopback SSH")

            payload = {
                "mode": "live",
                "connected": True,
                "endpoint": base_url,
                "public_url": public_url,
                "token_configured": bool(token),
                "version": "v0.3.5",
                "drivers": drivers_list,
                "apps": apps_list,
            }
            _cache_data = payload
            _cache_at = time.monotonic()
            return dict(payload)
        except Exception as exc:
            return {
                "mode": "live",
                "connected": False,
                "endpoint": base_url,
                "public_url": public_url,
                "token_configured": bool(token),
                "error": redact_secrets(str(exc)),
                "drivers": [],
                "apps": [],
            }


async def gocker_app_action(app_id: str, action: str) -> dict[str, Any]:
    if not _APP_ID_RE.match(app_id):
        raise ValueError(f"ID applicazione Gocker non valido: {app_id}")
    if action not in {"start", "stop", "restart", "deploy"}:
        raise ValueError(f"Azione Gocker non supportata: {action}")
    settings = get_settings()
    base_url = settings.gocker_url.rstrip("/")
    token = settings.gocker_api_token.strip()
    if not token:
        raise RuntimeError("GOCKER_API_TOKEN non configurato")
    if base_url:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    f"{base_url}/api/v1/apps/{app_id}/{action}",
                    headers={**_headers(token), "X-Gocker": "1"},
                    json={},
                )
        except httpx.HTTPError:
            return await _gocker_action_via_ssh(app_id, action, token)
        if resp.status_code >= 400:
            raise RuntimeError(f"Gocker {action} HTTP {resp.status_code}: {redact_secrets(resp.text[:200])}")
        invalidate_cache()
        return {"ok": True, "app_id": app_id, "action": action}
    return await _gocker_action_via_ssh(app_id, action, token)
