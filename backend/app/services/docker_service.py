"""Docker container management using real Docker Engine SDK with protected container enforcement."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import threading
import time
from typing import Any

import requests
from docker.errors import DockerException, NotFound

from app.db import utc_now_iso
from app.security import PROTECTED_CONTAINERS, redact_secrets
from app.services.system_monitor import is_demo_mode

_mock_lock = threading.RLock()
_CONTAINERS_CACHE_TTL_S = 15.0
_containers_cache: dict[tuple[bool, bool], tuple[float, dict[str, Any]]] = {}
_MOCK_CONTAINERS: list[dict[str, Any]] = [
    {
        "id": "c01a77f901a1",
        "name": "coolify",
        "image": "ghcr.io/coollabsio/coolify:latest",
        "status": "running",
        "state_text": "Up 14 days (healthy)",
        "ports": ["8000->8080/tcp"],
        "cpu_percent": 1.8,
        "mem_mb": 412.0,
        "coolify_managed": True,
        "logs": [
            "INFO Coolify control plane online on :8080",
            "INFO Scheduler heartbeat OK (0 failed jobs)",
            "INFO Docker socket connection healthy",
        ],
    },
    {
        "id": "c01a77f902b2",
        "name": "coolify-proxy",
        "image": "traefik:v3.1",
        "status": "running",
        "state_text": "Up 14 days (healthy)",
        "ports": ["80->80/tcp", "443->443/tcp"],
        "cpu_percent": 0.9,
        "mem_mb": 96.4,
        "coolify_managed": True,
        "logs": ["INF Traefik v3.1 ready"],
    },
    {
        "id": "pg16998a31c3",
        "name": "postgres-main",
        "image": "postgres:16-alpine",
        "status": "running",
        "state_text": "Up 14 days (healthy)",
        "ports": ["5432->5432/tcp"],
        "cpu_percent": 1.4,
        "mem_mb": 348.2,
        "coolify_managed": True,
        "logs": ["LOG database system is ready to accept connections"],
    },
    {
        "id": "rd72110b42d4",
        "name": "redis-cache",
        "image": "redis:7-alpine",
        "status": "running",
        "state_text": "Up 14 days",
        "ports": ["6379->6379/tcp"],
        "cpu_percent": 0.3,
        "mem_mb": 44.8,
        "coolify_managed": True,
        "logs": ["* Ready to accept connections tcp"],
    },
    {
        "id": "ol94001c53e5",
        "name": "ollama",
        "image": "ollama/ollama:rocm",
        "status": "running",
        "state_text": "Up 6 days",
        "ports": ["11434->11434/tcp"],
        "cpu_percent": 3.2,
        "mem_mb": 2680.0,
        "coolify_managed": False,
        "logs": ["time=2026-12-05T10:12:04Z level=INFO msg=\"Listening on [::]:11434\""],
    },
    {
        "id": "tg11022d64f6",
        "name": "tg-bot-server",
        "image": "mi9/tg-bot-server:1.2",
        "status": "running",
        "state_text": "Up 9 days",
        "ports": [],
        "cpu_percent": 0.4,
        "mem_mb": 68.5,
        "coolify_managed": False,
        "logs": ["[INFO] Polling Telegram updates...", "[OK] Heartbeat attivo"],
    },
    {
        "id": "tg33044e7507",
        "name": "tg-bot-ai",
        "image": "mi9/tg-bot-ai:1.0",
        "status": "running",
        "state_text": "Up 3 days",
        "ports": [],
        "cpu_percent": 0.5,
        "mem_mb": 84.0,
        "coolify_managed": False,
        "logs": ["[INFO] Collegato a Ollama http://host.docker.internal:11434"],
    },
    {
        "id": "wb55066f8618",
        "name": "web-portfolio-api",
        "image": "mi9/portfolio-api:2.4",
        "status": "exited",
        "state_text": "Exited (0) 4 hours ago",
        "ports": ["3000->3000/tcp"],
        "cpu_percent": 0.0,
        "mem_mb": 0.0,
        "coolify_managed": True,
        "logs": ["INFO Uvicorn running on http://0.0.0.0:3000"],
    },
]


def _docker_base_url() -> str | None:
    host = os.environ.get("DOCKER_HOST", "").strip()
    if host.startswith("tcp://"):
        return "http://" + host[6:].rstrip("/")
    if host.startswith("http://") or host.startswith("https://"):
        return host.rstrip("/")
    return None


def _get_docker_client() -> requests.Session | None:
    """Create a minimal HTTP session against the Docker API (no SDK inspect calls)."""
    if is_demo_mode():
        return None
    base = _docker_base_url()
    if not base:
        return None
    sess = requests.Session()
    sess.base_url = base  # type: ignore[attr-defined]
    try:
        resp = sess.get(base + "/_ping", timeout=6)
        if resp.status_code != 200:
            sess.close()
            return None
        return sess
    except requests.RequestException:
        sess.close()
        return None


def _docker_request(sess: Any, method: str, path: str, params: dict[str, Any] | None = None, timeout: float = 6) -> requests.Response:
    base = sess.base_url
    try:
        resp = sess.request(method, base + path, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise DockerException(str(exc)) from exc
    if resp.status_code == 404:
        raise NotFound(resp.text[:200])
    if resp.status_code >= 400:
        raise DockerException(f"Docker API {resp.status_code}: {resp.text[:200]}")
    return resp


def _raw_containers(sess: Any) -> list[dict[str, Any]]:
    resp = _docker_request(sess, "GET", "/containers/json", params={"all": "1", "size": "0"})
    return resp.json()


def _match_container(raw_list: list[dict[str, Any]], container_id: str) -> dict[str, Any]:
    ref = (container_id or "").strip()
    for c in raw_list:
        cid = str(c.get("Id") or "")
        names = c.get("Names") or [""]
        name = str(names[0] or "").lstrip("/")
        if ref and (cid == ref or cid.startswith(ref) or name == ref):
            return c
    # Compose projects use the project name (mi9-<slug>) while containers are named mi9-<slug>-<service>-1.
    for c in raw_list:
        labels = c.get("Labels") or {}
        if ref and labels.get("com.docker.compose.project") == ref:
            return c
    raise NotFound(f"No such container: {container_id}")


def _format_container_ports(raw: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for p in raw.get("Ports") or []:
        try:
            priv = p.get("PrivatePort")
            pub = p.get("PublicPort")
            proto = p.get("Type") or "tcp"
            if pub:
                out.append(f"{pub}->{priv}/{proto}")
            elif priv:
                out.append(f"{priv}/{proto}")
        except Exception:
            continue
    return out


def _image_tags_map(sess: Any) -> dict[str, list[str]]:
    try:
        resp = _docker_request(sess, "GET", "/images/json")
        out: dict[str, list[str]] = {}
        for img in resp.json():
            tags = list(img.get("RepoTags") or [])
            if tags:
                out[str(img.get("Id"))] = [str(t) for t in tags]
        return out
    except Exception:
        return {}


def _safe_image_tag(container: Any, attrs: dict[str, Any], image_tags: dict[str, list[str]] | None = None) -> str:
    if image_tags:
        for key in (attrs.get("ImageID"), attrs.get("Image")):
            tags = image_tags.get(str(key))
            if tags:
                return str(tags[0])
    return str(attrs.get("Image") or "unknown")


def _read_container_stats(sess: Any, raw: dict[str, Any]) -> tuple[float | None, float | None]:
    if str(raw.get("State") or "").lower() != "running":
        return 0.0, 0.0
    try:
        cid = str(raw.get("Id"))
        resp = _docker_request(sess, "GET", f"/containers/{cid}/stats", params={"stream": "false"}, timeout=8)
        stats = resp.json()
        cpu_stats = stats.get("cpu_stats", {})
        precpu_stats = stats.get("precpu_stats", {})
        cpu_delta = (cpu_stats.get("cpu_usage", {}).get("total_usage", 0)) - (
            precpu_stats.get("cpu_usage", {}).get("total_usage", 0)
        )
        system_delta = (cpu_stats.get("system_cpu_usage", 0)) - (precpu_stats.get("system_cpu_usage", 0))
        online_cpus = cpu_stats.get("online_cpus") or len(cpu_stats.get("cpu_usage", {}).get("percpu_usage") or [1])
        cpu_pct = (
            round((cpu_delta / system_delta) * online_cpus * 100.0, 2)
            if system_delta > 0 and cpu_delta >= 0
            else 0.0
        )
        mem_stats = stats.get("memory_stats", {})
        mem_cache = (mem_stats.get("stats") or {}).get("cache", 0) or (mem_stats.get("stats") or {}).get("inactive_file", 0)
        mem_usage = max(0, int(mem_stats.get("usage", 0)) - int(mem_cache))
        mem_mb = round(mem_usage / (1024 * 1024), 1)
        return cpu_pct, mem_mb
    except Exception:
        return None, None


def _demux_docker_logs(data: bytes) -> bytes:
    """Strip Docker multiplexed stream headers when present; return raw bytes otherwise."""
    if not data or data[0] not in (0, 1, 2) or len(data) < 8:
        return data
    if data[1:4] != b"\x00\x00\x00":
        return data
    out = bytearray()
    i = 0
    while i + 8 <= len(data):
        if data[i] not in (0, 1, 2) or data[i + 1:i + 4] != b"\x00\x00\x00":
            return data
        size = int.from_bytes(data[i + 4:i + 8], "big")
        out += data[i + 8:i + 8 + size]
        i += 8 + size
    return bytes(out)


def list_containers(include_stats: bool = True) -> dict[str, Any]:
    cache_key = (include_stats, True)
    now = time.monotonic()
    if not is_demo_mode():
        with _mock_lock:
            cached = _containers_cache.get(cache_key)
            if cached and (now - cached[0]) < _CONTAINERS_CACHE_TTL_S:
                return dict(cached[1])
    sess = _get_docker_client()
    if sess is None:
        if not is_demo_mode():
            return {"mode": "error", "error": "Docker daemon non raggiungibile", "containers": []}
        with _mock_lock:
            items = [{k: v for k, v in c.items() if k != "logs"} for c in _MOCK_CONTAINERS]
            return {"mode": "demo", "error": None, "containers": items}

    try:
        raw_list = _raw_containers(sess)
        image_tags = _image_tags_map(sess)
        stats_map: dict[str, tuple[float | None, float | None]] = {}
        if include_stats and raw_list:
            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = {str(c.get("Id"))[:12]: pool.submit(_read_container_stats, sess, c) for c in raw_list}
                for cid, fut in futures.items():
                    try:
                        stats_map[cid] = fut.result(timeout=8.0)
                    except Exception:
                        stats_map[cid] = (None, None)

        containers = []
        for c in raw_list:
            attrs = c or {}
            cid = str(attrs.get("Id") or "")
            names = attrs.get("Names") or [""]
            name = str(names[0] or "").lstrip("/")
            state = attrs.get("State") or ""
            status_txt = attrs.get("Status") or state
            labels = attrs.get("Labels") or {}
            coolify_managed = any(k.startswith("coolify") for k in labels)
            mi9_managed = labels.get("mi9.managed") == "true"
            cpu_pct, mem_mb = stats_map.get(cid[:12], (None, None))
            containers.append(
                {
                    "id": cid[:12],
                    "name": name,
                    "image": _safe_image_tag(None, attrs, image_tags),
                    "status": str(state),
                    "state_text": str(status_txt),
                    "ports": _format_container_ports(attrs),
                    "cpu_percent": cpu_pct,
                    "mem_mb": mem_mb,
                    "coolify_managed": coolify_managed,
                    "mi9_managed": mi9_managed,
                    "protected": name in PROTECTED_CONTAINERS,
                }
            )
        containers.sort(key=lambda x: (x["status"] != "running", x["name"]))
        res = {"mode": "live", "error": None, "containers": containers}
        with _mock_lock:
            _containers_cache[cache_key] = (time.monotonic(), res)
        return dict(res)
    except DockerException as exc:
        return {"mode": "error", "error": str(exc), "containers": []}
    finally:
        sess.close()


def is_protected_container(container_id: str) -> bool:
    """Resolve container id or name and return True if it matches PROTECTED_CONTAINERS."""
    if container_id in PROTECTED_CONTAINERS:
        return True
    sess = _get_docker_client()
    if sess is None:
        with _mock_lock:
            return any(
                (c["id"] == container_id or c["name"] == container_id)
                and c["name"] in PROTECTED_CONTAINERS
                for c in _MOCK_CONTAINERS
            )
    try:
        raw = _match_container(_raw_containers(sess), container_id)
        name = str((raw.get("Names") or [""])[0] or "").lstrip("/")
        return name in PROTECTED_CONTAINERS
    except Exception:
        return False
    finally:
        sess.close()


def container_action(container_id: str, action: str, is_agent: bool = False) -> dict[str, Any]:
    if action not in {"start", "stop", "restart"}:
        raise ValueError(f"Azione non valida: {action}")
    if is_agent and container_id in PROTECTED_CONTAINERS:
        raise PermissionError(f"Container protetto non accessibile agli agenti: {container_id}")

    sess = _get_docker_client()
    if sess is None:
        if not is_demo_mode():
            raise RuntimeError("Docker daemon non raggiungibile")
        with _mock_lock:
            for c in _MOCK_CONTAINERS:
                if c["id"] == container_id or c["name"] == container_id:
                    if is_agent and (c["name"] in PROTECTED_CONTAINERS):
                        raise PermissionError(f"Container protetto non controllabile dagli agenti: {c['name']}")
                    ts = utc_now_iso()
                    if action == "start":
                        c["status"] = "running"
                        c["state_text"] = "Up just now"
                        c["cpu_percent"] = 0.8
                        c["mem_mb"] = 128.0
                        c["logs"].append(f"[{ts}] Container avviato manualmente da dashboard")
                    elif action == "stop":
                        c["status"] = "exited"
                        c["state_text"] = "Exited (0) just now"
                        c["cpu_percent"] = 0.0
                        c["mem_mb"] = 0.0
                        c["logs"].append(f"[{ts}] Container fermato manualmente da dashboard")
                    elif action == "restart":
                        c["status"] = "running"
                        c["state_text"] = "Up just now (restarted)"
                        c["cpu_percent"] = 1.1
                        c["mem_mb"] = max(c["mem_mb"], 96.0)
                        c["logs"].append(f"[{ts}] Container riavviato manualmente da dashboard")
                    c["logs"] = c["logs"][-200:]
                    return {"ok": True, "mode": "demo", "container": {k: v for k, v in c.items() if k != "logs"}}
            raise KeyError(f"Container non trovato: {container_id}")

    try:
        raw = _match_container(_raw_containers(sess), container_id)
        cid = str(raw.get("Id"))
        name = str((raw.get("Names") or [""])[0] or "").lstrip("/")
        if is_agent:
            labels = raw.get("Labels") or {}
            if name in PROTECTED_CONTAINERS or labels.get("mi9.managed") != "true":
                raise PermissionError(
                    f"Agente non autorizzato su container '{name}' (richiede label mi9.managed=true)"
                )
        params = {"t": "8"} if action in {"stop", "restart"} else None
        _docker_request(sess, "POST", f"/containers/{cid}/{action}", params=params, timeout=15)
        fresh = _match_container(_raw_containers(sess), cid)
        return {
            "ok": True,
            "mode": "live",
            "container": {
                "id": cid[:12],
                "name": str((fresh.get("Names") or [""])[0] or "").lstrip("/"),
                "status": str(fresh.get("State") or ""),
            },
        }
    except NotFound as exc:
        raise KeyError(f"Container non trovato: {container_id}") from exc
    finally:
        sess.close()


def get_container_logs(container_id: str, tail: int = 120, is_agent: bool = False) -> dict[str, Any]:
    if is_agent and container_id in PROTECTED_CONTAINERS:
        raise PermissionError(f"Log container protetto non accessibili agli agenti: {container_id}")
    sess = _get_docker_client()
    if sess is None:
        if not is_demo_mode():
            raise RuntimeError("Docker daemon non raggiungibile")
        with _mock_lock:
            for c in _MOCK_CONTAINERS:
                if c["id"] == container_id or c["name"] == container_id:
                    if is_agent and (c["name"] in PROTECTED_CONTAINERS):
                        raise PermissionError(f"Log container protetto non accessibili agli agenti: {c['name']}")
                    return {
                        "id": c["id"],
                        "name": c["name"],
                        "mode": "demo",
                        "lines": [redact_secrets(l) for l in c["logs"][-tail:]],
                    }
            raise KeyError(f"Container non trovato: {container_id}")

    try:
        raw = _match_container(_raw_containers(sess), container_id)
        cid = str(raw.get("Id"))
        name = str((raw.get("Names") or [""])[0] or "").lstrip("/")
        if is_agent:
            labels = raw.get("Labels") or {}
            if name in PROTECTED_CONTAINERS or labels.get("mi9.managed") != "true":
                raise PermissionError(f"Log container '{name}' non accessibili a token agente")
        resp = _docker_request(
            sess,
            "GET",
            f"/containers/{cid}/logs",
            params={"stdout": "1", "stderr": "1", "timestamps": "0", "tail": str(tail)},
            timeout=10,
        )
        raw_bytes = _demux_docker_logs(resp.content)
        text = raw_bytes.decode("utf-8", errors="replace")
        lines = [redact_secrets(line) for line in text.splitlines() if line.strip()]
        return {"id": cid[:12], "name": name, "mode": "live", "lines": lines}
    except NotFound as exc:
        raise KeyError(f"Container non trovato: {container_id}") from exc
    finally:
        sess.close()
