"""Unified auto-discovery & health verification across Docker, systemd, cron, processes, and Tailscale."""

from __future__ import annotations

import asyncio
import fnmatch
import json
import re
import shlex
import time
from typing import Any

import httpx

from app.config import get_settings
from app.db import utc_now_iso
from app.services import docker_service, processes_service, ssh_service
from app.services.system_monitor import is_demo_mode

_CACHE_TTL_S = 20.0
_cache_lock = asyncio.Lock()
_cache_payload: dict[str, Any] | None = None
_cache_at: float = 0.0

_DOCKER_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
_UNIT_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9@_.-]{0,120}\.(service|timer)$")

CATEGORIES: list[dict[str, str]] = [
    {"id": "infrastruttura", "label": "Infrastruttura"},
    {"id": "ai", "label": "Intelligenza artificiale"},
    {"id": "bot_automazioni", "label": "Bot e automazioni"},
    {"id": "monitoraggio", "label": "Monitoraggio"},
    {"id": "streaming", "label": "Streaming"},
    {"id": "database", "label": "Database"},
    {"id": "esperimenti", "label": "Esperimenti e sviluppo"},
    {"id": "pianificate", "label": "Attività pianificate"},
]

_STATE_LABELS = {
    "healthy": "Attivo",
    "error": "Errore",
    "inactive": "Inattivo",
    "degraded": "Degradato",
    "experiment": "Esperimento",
}

_PROTECTED_DOCKER = frozenset({"mi9-dashboard"})
_PROTECTED_SYSTEMD = frozenset(
    {
        "ssh.service",
        "sshd.service",
        "docker.service",
        "containerd.service",
        "tailscaled.service",
        "networking.service",
        "systemd-networkd.service",
        "ufw.service",
    }
)

_HOST_PROBE_SCRIPT = r'''
import json, os, re, subprocess, time, urllib.request, urllib.error
from pathlib import Path

def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:
        return 1, "", str(e)

out = {
    "user_units": [],
    "system_units": [],
    "timers": [],
    "cron": [],
    "processes": [],
    "ports": [],
    "tailscale": {"running": False, "dns_name": "", "tailnet_ip": "", "routes": []},
    "tmux": [],
    "screen": [],
    "projects": [],
    "supervisor": None,
    "log_tails": {},
    "local_probes": {},
}

# 1. User systemd units (from ~/.config/systemd/user/*.service + active/failed list-units)
unit_files = {}
user_dir = Path.home() / ".config/systemd/user"
if user_dir.exists():
    for f in user_dir.glob("*.service"):
        unit_files[f.name] = "user-file"

_, lu_out, _ = run(["systemctl", "--user", "list-units", "--type=service", "--all", "--no-pager", "--no-legend", "--plain"])
active_map = {}
for line in lu_out.splitlines():
    parts = line.split(None, 4)
    if len(parts) >= 4 and parts[0].endswith(".service"):
        active_map[parts[0]] = {"active": parts[2], "sub": parts[3], "description": parts[4] if len(parts) > 4 else ""}

for u in sorted(set(unit_files.keys()) | set(active_map.keys())):
    if u.startswith(("app-", "dbus", "dirmngr", "gpg-", "keyboxd", "launchpadlib", "pk-", "snapd.", "ssh-agent", "xdg-")):
        continue
    if u not in unit_files and active_map.get(u, {}).get("active") in ("inactive", None):
        continue
    _, show_out, _ = run([
        "systemctl", "--user", "show", u,
        "--property=Id,Type,Description,ActiveState,SubState,UnitFileState,MainPID,MemoryCurrent,ExecMainStartTimestamp,ExecMainExitTimestamp,ExecMainStatus,Result,FragmentPath"
    ])
    props = dict(l.split("=", 1) for l in show_out.splitlines() if "=" in l)
    if not props.get("FragmentPath") and u not in unit_files:
        continue
    out["user_units"].append({
        "unit": u,
        "scope": "user",
        "type": props.get("Type", "simple"),
        "description": props.get("Description") or active_map.get(u, {}).get("description", ""),
        "active": props.get("ActiveState") or active_map.get(u, {}).get("active", "inactive"),
        "sub": props.get("SubState") or active_map.get(u, {}).get("sub", "dead"),
        "enabled": props.get("UnitFileState") or unit_files.get(u, ""),
        "main_pid": int(props.get("MainPID") or 0),
        "memory_bytes": int(props["MemoryCurrent"]) if (props.get("MemoryCurrent", "").isdigit()) else 0,
        "started_at": props.get("ExecMainStartTimestamp", ""),
        "exited_at": props.get("ExecMainExitTimestamp", ""),
        "exit_status": int(props["ExecMainStatus"]) if (props.get("ExecMainStatus", "").isdigit()) else 0,
        "result": props.get("Result", ""),
    })

# 2. Key + failed + custom /etc/systemd/system/*.service units
key_sys = [
    "docker.service", "containerd.service", "tailscaled.service", "ssh.service",
    "fail2ban.service", "cron.service", "smartmontools.service",
    "homeserver-backup.service", "homeserver-healthcheck.service",
]
sys_dir = Path("/etc/systemd/system")
if sys_dir.exists():
    for f in sorted(sys_dir.glob("*.service")):
        name = f.name
        if name == "iscsi.service" or name.startswith(("snap.", "dbus-", "chronyd.", "sshd.", "syslog.", "vmtoolsd.", "smartd.")):
            continue
        if f.is_symlink() and str(f.resolve()) == "/dev/null":
            continue
        if name not in key_sys:
            key_sys.append(name)

_, failed_out, _ = run(["systemctl", "--failed", "--type=service", "--no-pager", "--no-legend", "--plain"])
for line in failed_out.splitlines():
    p = line.split()
    if p and p[0].endswith(".service") and p[0] not in key_sys:
        key_sys.append(p[0])

for u in key_sys:
    _, show_out, _ = run([
        "systemctl", "show", u,
        "--property=Id,Type,Description,ActiveState,SubState,UnitFileState,MainPID,MemoryCurrent,ExecMainStartTimestamp,ExecMainExitTimestamp,ExecMainStatus,Result,LoadState"
    ])
    props = dict(l.split("=", 1) for l in show_out.splitlines() if "=" in l)
    if props.get("LoadState") == "not-found":
        continue
    out["system_units"].append({
        "unit": u,
        "scope": "system",
        "type": props.get("Type", "simple"),
        "description": props.get("Description", ""),
        "active": props.get("ActiveState", "inactive"),
        "sub": props.get("SubState", "dead"),
        "enabled": props.get("UnitFileState", ""),
        "main_pid": int(props.get("MainPID") or 0),
        "memory_bytes": int(props["MemoryCurrent"]) if (props.get("MemoryCurrent", "").isdigit()) else 0,
        "started_at": props.get("ExecMainStartTimestamp", ""),
        "exited_at": props.get("ExecMainExitTimestamp", ""),
        "exit_status": int(props["ExecMainStatus"]) if (props.get("ExecMainStatus", "").isdigit()) else 0,
        "result": props.get("Result", ""),
    })

# 3. Timers (user + key system)
for scope, cmd in [
    ("user", ["systemctl", "--user", "list-timers", "--all", "--no-pager", "--no-legend"]),
    ("system", ["systemctl", "list-timers", "--all", "--no-pager", "--no-legend"]),
]:
    _, tout, _ = run(cmd)
    for line in tout.splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.search(r"(\S+\.timer)\s+(\S+\.service)$", s)
        if not m:
            continue
        timer_unit, target_unit = m.group(1), m.group(2)
        if scope == "system" and timer_unit.startswith(("apt-", "dpkg-", "e2scrub", "fwupd", "man-db", "motd-", "snapd.", "sysstat-", "systemd-", "ua-", "update-notifier", "xfs_scrub", "apport-")):
            continue
        _, tshow, _ = run(
            (["systemctl", "--user"] if scope == "user" else ["systemctl"])
            + ["show", timer_unit, "--property=NextElapseUSecRealtime,LastTriggerUSec,ActiveState,SubState"]
        )
        tprops = dict(l.split("=", 1) for l in tshow.splitlines() if "=" in l)
        out["timers"].append({
            "unit": timer_unit,
            "activates": target_unit,
            "scope": scope,
            "active": tprops.get("ActiveState", "inactive"),
            "sub": tprops.get("SubState", "dead"),
            "next_run": tprops.get("NextElapseUSecRealtime", ""),
            "last_run": tprops.get("LastTriggerUSec", ""),
        })

# 4. Crontab
_, cron_out, _ = run(["crontab", "-l"])
for line in cron_out.splitlines():
    s = line.strip()
    if not s or s.startswith("#"):
        continue
    parts = s.split(None, 5)
    if len(parts) == 6:
        out["cron"].append({"schedule": " ".join(parts[:5]), "command": parts[5]})

# 5. Host processes
_, ps_out, _ = run(["ps", "-eo", "pid,ppid,user,%cpu,rss,etimes,stat,comm,args", "--sort=-rss", "--no-headers"])
for line in ps_out.splitlines():
    parts = line.split(None, 8)
    if len(parts) < 8:
        continue
    try:
        pid, ppid = int(parts[0]), int(parts[1])
        user, cpu = parts[2], float(parts[3])
        rss_kb, etimes = int(parts[4]), int(parts[5])
        stat, comm = parts[6], parts[7]
        args = parts[8] if len(parts) > 8 else comm
    except ValueError:
        continue
    if args.startswith("[") and args.endswith("]"):
        continue
    in_container = False
    try:
        cg = Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8", errors="ignore")
        in_container = ("docker" in cg) or ("containerd" in cg)
    except OSError:
        pass
    out["processes"].append({
        "pid": pid, "ppid": ppid, "user": user, "cpu": cpu,
        "mem_mb": round(rss_kb / 1024.0, 1), "etimes": etimes,
        "stat": stat, "comm": comm, "args": args[:240],
        "in_container": in_container,
    })

# 6. Listening ports
_, ss_out, _ = run(["ss", "-tulpnH"])
for line in ss_out.splitlines():
    parts = line.split()
    if len(parts) < 5:
        continue
    local = parts[4]
    proc_col = " ".join(parts[6:]) if len(parts) > 6 else ""
    pm = re.search(r':(\d+)$', local)
    if not pm:
        continue
    pid_m = re.search(r'pid=(\d+)', proc_col)
    out["ports"].append({
        "proto": parts[0], "local": local, "port": int(pm.group(1)),
        "pid": int(pid_m.group(1)) if pid_m else None,
    })

# 7. Tailscale status + serve
_, ts_out, _ = run(["tailscale", "status", "--json"])
if ts_out.strip().startswith("{"):
    try:
        tsj = json.loads(ts_out)
        self_node = tsj.get("Self") or {}
        ips = self_node.get("TailscaleIPs") or []
        out["tailscale"]["running"] = tsj.get("BackendState") == "Running"
        out["tailscale"]["dns_name"] = (self_node.get("DNSName") or "").rstrip(".")
        out["tailscale"]["tailnet_ip"] = ips[0] if ips else ""
    except Exception:
        pass

_, ts_serve, _ = run(["tailscale", "serve", "status"])
cur_url, cur_public = "", False
for line in ts_serve.splitlines():
    s = line.strip()
    if s.startswith(("https://", "http://")):
        cur_public = "(Funnel on)" in s
        cur_url = s.split()[0]
    elif "proxy http://" in s and cur_url:
        target = s.split("proxy ", 1)[1].strip()
        pm = re.search(r":(\d+)$", target)
        out["tailscale"]["routes"].append({
            "url": cur_url, "target": target,
            "port": int(pm.group(1)) if pm else None, "funnel": cur_public,
        })

# 8. tmux / screen
rc_tm, tm_out, _ = run(["tmux", "ls"])
if rc_tm == 0:
    out["tmux"] = [l for l in tm_out.splitlines() if l.strip()]
rc_sc, sc_out, _ = run(["screen", "-ls"])
if rc_sc == 0:
    out["screen"] = [l for l in sc_out.splitlines() if "\t" in l]

# 9. Filesystem projects (Compose stacks or standalone Python/Node bots)
for root_str in ("/srv/docker", "/srv/apps", "/srv/projects", "/home/ersi/ai-infra/projects"):
    root = Path(root_str)
    if not root.exists():
        continue
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        has_compose = (d / "docker-compose.yml").exists() or (d / "compose.yml").exists()
        has_app = any((d / f).exists() for f in ("bot.py", "main.py", "app.py", "package.json", "pyproject.toml"))
        if has_compose or has_app:
            out["projects"].append({
                "name": d.name,
                "path": str(d),
                "has_compose": has_compose,
            })

# 10. Supervisor removed (archived)

for k, p in {
    "phase7": Path.home() / "ai-infra/projects/amazon-discovery-lab/phase7/logs/daemon.log",
    "phase2": Path.home() / "ai-infra/projects/amazon-discovery-lab/phase2/logs/monitor.log",
    "ai_health": Path.home() / "ai-infra/logs/health.log",
}.items():
    if p.exists():
        try:
            st = p.stat()
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
            out["log_tails"][k] = {"age_s": int(time.time() - st.st_mtime), "lines": lines}
        except Exception:
            pass

# 11. Probe known + newly discovered local TCP listening HTTP ports
known_probes = {
    "systemd_user:gocker.service": "http://127.0.0.1:8000/healthz",
    "systemd_user:opencode-server.service": "http://127.0.0.1:4096/",
    "systemd_user:opencode-orchestrator.service": "http://127.0.0.1:4097/",
    "systemd_user:phase7-shadow.service": "http://127.0.0.1:8766/health",
    "docker:torrentio-corsaro-blu": "http://127.0.0.1:7000/health",
    "docker:aiostreams-public-proxy": "http://127.0.0.1:8443/",
    "docker:aiostreams": "http://127.0.0.1:3000/api/v1/status",
    "docker:jackett": "http://127.0.0.1:9117/",
}
non_http_ports = {22, 53, 323, 5432, 6379, 41641}
known_ports = {8000, 4096, 4097, 8765, 7000, 8443, 3000, 9117, 8088}
for pe in out["ports"]:
    pnum = pe.get("port")
    if pe.get("proto") == "tcp" and pnum and pnum not in known_ports and pnum not in non_http_ports:
        if any(pe.get("local", "").startswith(prefix) for prefix in ("127.0.0.1:", "0.0.0.0:", "[::]:")):
            known_probes[f"port:{pnum}"] = f"http://127.0.0.1:{pnum}/"

for key, url in known_probes.items():
    t0 = time.monotonic()
    try:
        r = urllib.request.urlopen(url, timeout=1.2)
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        out["local_probes"][key] = {"ok": r.status < 500, "detail": f"HTTP {r.status} ({ms} ms)"}
    except urllib.error.HTTPError as e:
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        out["local_probes"][key] = {"ok": e.code < 500, "detail": f"HTTP {e.code} ({ms} ms)"}
    except Exception as e:
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        out["local_probes"][key] = {"ok": False, "detail": f"Probe fallito ({type(e).__name__})"}

print(json.dumps(out))
'''


def invalidate_cache() -> None:
    global _cache_payload, _cache_at
    _cache_payload = None
    _cache_at = 0.0


def _validate_service_id(service_id: str) -> tuple[str, str]:
    kind, sep, target = service_id.partition(":")
    if not sep or not target:
        raise ValueError(f"ID servizio non valido: {service_id}")
    if kind == "docker":
        if not _DOCKER_ID_RE.match(target):
            raise ValueError(f"Nome container non valido: {target}")
        return kind, target
    if kind in {"systemd_user", "systemd_system"}:
        if not _UNIT_ID_RE.match(target):
            raise ValueError(f"Nome unità systemd non valido: {target}")
        return kind, target
    raise ValueError(f"Tipo servizio non supportato: {kind}")


def _categorize(name: str, text: str, kind: str) -> str:
    s = f"{name} {text}".lower()
    if kind in {"timer", "cron"} or ("backup" in s and kind != "docker"):
        return "pianificate"
    if any(k in s for k in ("postgres", "redis", "mariadb", "mysql", "mongo", "sqlite")):
        return "database"
    if any(k in s for k in ("aiostream", "jackett", "torrentio", "plex", "jellyfin", "stremio")):
        return "streaming"
    if "phase7-shadow" in s or any(k in s for k in ("sniper", "bot", "telegram", "watcher", "automation")):
        return "bot_automazioni"
    if any(k in s for k in ("amazon-discovery", "lab", "benchmark", "shadow", "experiment", "prototype", "tmux", "screen")):
        return "esperimenti"
    if any(k in s for k in ("opencode", "orchestrator", "ollama", "llama", "ai-infra")):
        return "ai"
    if any(k in s for k in ("opsdeck", "mi9-dashboard", "health", "monitor", "sentinel", "sysstat", "smartd", "fail2ban")):
        return "monitoraggio"
    return "infrastruttura"


def _classify_systemd_unit(u: dict[str, Any], timer_info: dict[str, Any] | None) -> tuple[str, str, str]:
    """Classify systemd unit distinguishing active, timer-driven oneshot OK/failed, completed batch, and inactive."""
    active = u.get("active", "inactive")
    sub = u.get("sub", "dead")
    utype = u.get("type", "simple")
    result = u.get("result", "")
    exit_code = int(u.get("exit_status") or 0)
    exited_at = (u.get("exited_at") or "").strip()

    if active == "failed" or result == "failed" or (exit_code != 0 and active != "active"):
        return "error", "Errore", f"Unità fallita (result={result or 'failed'}, exit={exit_code})"

    if active == "active" and sub in {"running", "exited"}:
        return "healthy", "Attivo", f"systemd attivo ({sub})"

    if active == "activating":
        return "healthy", "In esecuzione", f"Unità in esecuzione ({sub})"

    # Timer-driven oneshot services
    if utype == "oneshot" or timer_info is not None:
        if timer_info and timer_info.get("active") == "active":
            if result == "success" and exit_code == 0:
                return "healthy", "Completato (OK)", f"Oneshot riuscito (exit=0) · timer {timer_info['unit']} attivo"
            return "healthy", "In attesa timer", f"Gestito da timer {timer_info['unit']}"
        if exited_at and result == "success" and exit_code == 0:
            return "inactive", "Completato", "Esecuzione oneshot completata (exit=0), timer non attivo"
        return "inactive", "Inattivo", f"Oneshot inattivo ({active}/{sub})"

    # Batch service that exited cleanly (e.g. amazon-discovery-monitor.service after 100 polls)
    if exited_at and result == "success" and exit_code == 0:
        return "inactive", "Completato", "Run completata con successo (exit=0)"

    return "inactive", "Inattivo", f"Inattivo ({active}/{sub}, exit={exit_code})"


def _is_standalone_script_or_bot(proc: dict[str, Any]) -> bool:
    """Detect any non-system script/bot/service process dynamically without a hardcoded app list."""
    args = proc.get("args", "")
    comm = proc.get("comm", "")
    low = f"{comm} {args}".lower()
    if any(x in low for x in (
        "unattended-upgrade", "networkd-dispatcher", "fail2ban-server", "opencode-pty",
        "(sd-pam)", "systemd --user", "dbus-daemon", "-bash", "bash -s", "sshd-session:",
        "sshd: /usr/sbin/sshd", "containerd-shim", "docker-proxy", "nginx: worker", "nginx: master",
        "ps -eo pid,ppid", "python3 -c import json, os, re",
    )):
        return False
    if proc.get("user") == "root" and not any(t in low for t in ("/srv/", "/opt/", "bot", "sniper", "llama", "cloudflared")):
        return False
    runtimes = ("python", "node", "bun", "deno", "uvicorn", "gunicorn", "ruby", "php", "bash ", "sh ", "opencode", "gocker", "cloudflared", "caddy")
    paths = ("/home/ersi/", "/srv/", "/opt/", "/usr/local/bin/")
    return any(r in low for r in runtimes) or any(p in low for p in paths)


def _compute_tree_stats(
    root_pid: int,
    by_ppid: dict[int, list[dict[str, Any]]],
    by_pid: dict[int, dict[str, Any]],
) -> tuple[float, float, set[int]]:
    if root_pid <= 0 or root_pid not in by_pid:
        return 0.0, 0.0, set()
    visited: set[int] = set()
    stack = [root_pid]
    cpu = 0.0
    mem = 0.0
    while stack:
        pid = stack.pop()
        if pid in visited:
            continue
        visited.add(pid)
        proc = by_pid.get(pid)
        if proc:
            cpu += float(proc.get("cpu", 0.0))
            mem += float(proc.get("mem_mb", 0.0))
        for child in by_ppid.get(pid, []):
            stack.append(child["pid"])
    return round(cpu, 1), round(mem, 1), visited


async def _probe_http(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str) -> dict[str, Any]:
    async with sem:
        t0 = time.monotonic()
        try:
            resp = await client.get(url, follow_redirects=False)
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            return {
                "ok": resp.status_code < 500,
                "status_code": resp.status_code,
                "latency_ms": ms,
                "detail": f"HTTP {resp.status_code} ({ms} ms)",
            }
        except Exception as exc:
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            return {
                "ok": False,
                "status_code": None,
                "latency_ms": ms,
                "detail": f"Probe fallito ({type(exc).__name__})",
            }


def _make_item(
    *,
    sid: str,
    name: str,
    display_name: str,
    source: str,
    category: str,
    state: str,
    health_reason: str,
    description: str,
    state_label: str | None = None,
    cpu_percent: float = 0.0,
    mem_mb: float = 0.0,
    pid: int | None = None,
    uptime_seconds: int | None = None,
    last_activity: str | None = None,
    ports: list[str] | None = None,
    access_urls: list[str] | None = None,
    manageable: bool = False,
    allowed_actions: list[str] | None = None,
    target: str = "",
    scope: str = "",
) -> dict[str, Any]:
    return {
        "id": sid,
        "name": name,
        "display_name": display_name,
        "source": source,
        "category": category,
        "state": state,
        "state_label": state_label or _STATE_LABELS.get(state, state),
        "health_reason": health_reason,
        "description": description,
        "cpu_percent": cpu_percent,
        "mem_mb": mem_mb,
        "pid": pid,
        "uptime_seconds": uptime_seconds,
        "last_activity": last_activity,
        "ports": ports or [],
        "access_urls": access_urls or [],
        "manageable": manageable,
        "allowed_actions": allowed_actions or [],
        "target": target,
        "scope": scope,
    }


def _demo_inventory() -> dict[str, Any]:
    now = utc_now_iso()
    services = [
        _make_item(
            sid="systemd_user:gocker.service",
            name="gocker.service",
            display_name="Gocker PaaS",
            source="systemd_user",
            category="infrastruttura",
            state="healthy",
            health_reason="systemd user active · HTTP 200 (2.1 ms)",
            description="Gocker Application Deployment Panel (v0.3.5)",
            cpu_percent=0.1,
            mem_mb=40.5,
            pid=3858899,
            uptime_seconds=3600,
            last_activity=now,
            ports=["127.0.0.1:8000", "127.0.0.1:8089"],
            access_urls=["https://server.example.ts.net:4445"],
            manageable=True,
            allowed_actions=["restart", "stop"],
            target="gocker.service",
            scope="user",
        ),
        _make_item(
            sid="docker:mi9-dashboard",
            name="mi9-dashboard",
            display_name="OpsDeck Control Center",
            source="docker",
            category="monitoraggio",
            state="healthy",
            health_reason="Docker healthy · HTTP 200 (1.8 ms)",
            description="Dashboard centrale di controllo server",
            cpu_percent=0.9,
            mem_mb=55.0,
            ports=["0.0.0.0:8088->8000/tcp"],
            access_urls=["https://server.example.ts.net:4447"],
            target="mi9-dashboard",
            scope="docker",
        ),
        _make_item(
            sid="systemd_user:phase7-shadow.service",
            name="phase7-shadow.service",
            display_name="Phase 7 Shadow Lab",
            source="systemd_user",
            category="esperimenti",
            state="experiment",
            health_reason="Esperimento shadow attivo · HTTP 200 (4.0 ms)",
            description="Amazon Deal Discovery Lab - Phase 7 shadow",
            cpu_percent=1.3,
            mem_mb=268.0,
            pid=2818052,
            uptime_seconds=51800,
            last_activity=now,
            ports=["127.0.0.1:8765", "127.0.0.1:8766"],
            manageable=True,
            allowed_actions=["restart", "stop"],
            target="phase7-shadow.service",
            scope="user",
        ),
        _make_item(
            sid="systemd_system:homeserver-backup.service",
            name="homeserver-backup.service",
            display_name="homeserver-backup",
            source="systemd_system",
            category="pianificate",
            state="healthy",
            state_label="Completato (OK)",
            health_reason="Oneshot riuscito (exit=0) · timer homeserver-backup.timer attivo",
            description="Homeserver Critical Config & OpsDeck Local Backup",
            target="homeserver-backup.service",
            scope="system",
        ),
        _make_item(
            sid="project:warehouse-sniper",
            name="warehouse-sniper",
            display_name="warehouse-sniper",
            source="project",
            category="bot_automazioni",
            state="inactive",
            health_reason="Stack Compose presente su disco ma non in esecuzione",
            description="/home/ersi/ai-infra/projects/warehouse-sniper",
            target="warehouse-sniper",
            scope="project",
        ),
    ]
    return {
        "timestamp": now,
        "mode": "demo",
        "categories": CATEGORIES,
        "summary": {
            "total": len(services),
            "healthy": 3,
            "error": 0,
            "inactive": 1,
            "degraded": 0,
            "experiment": 1,
        },
        "tailscale": {
            "running": True,
            "dns_name": "server.example.ts.net",
            "tailnet_ip": "100.64.0.10",
            "routes": [],
        },
        "scheduled_tasks": [],
        "anomalies": [],
        "services": services,
    }


async def get_inventory(force_refresh: bool = False) -> dict[str, Any]:
    global _cache_payload, _cache_at
    if is_demo_mode():
        return _demo_inventory()

    now = time.monotonic()
    async with _cache_lock:
        if not force_refresh and _cache_payload is not None and (now - _cache_at) < _CACHE_TTL_S:
            return dict(_cache_payload)

        host_data: dict[str, Any] = {
            "user_units": [], "system_units": [], "timers": [], "cron": [],
            "processes": [], "ports": [],
            "tailscale": {"running": False, "dns_name": "", "tailnet_ip": "", "routes": []},
            "tmux": [], "screen": [], "projects": [], "supervisor": None,
            "log_tails": {}, "local_probes": {},
        }
        if ssh_service.resolve_ssh_connection_kwargs(None) is not None:
            rc, out, _ = await ssh_service.exec_ssh_command(
                f"python3 -c {shlex.quote(_HOST_PROBE_SCRIPT)}",
                timeout=12.0,
            )
            if rc == 0 and out.strip().startswith("{"):
                try:
                    host_data = json.loads(out)
                except json.JSONDecodeError:
                    pass

        docker_res = await asyncio.to_thread(docker_service.list_containers)
        containers = docker_res.get("containers", []) if isinstance(docker_res, dict) else docker_res

        processes = host_data.get("processes", [])
        by_pid = {p["pid"]: p for p in processes}
        by_ppid: dict[int, list[dict[str, Any]]] = {}
        for p in processes:
            by_ppid.setdefault(p["ppid"], []).append(p)

        ports_by_pid: dict[int, list[int]] = {}
        for pe in host_data.get("ports", []):
            if pe.get("pid") and pe.get("port"):
                ports_by_pid.setdefault(pe["pid"], []).append(pe["port"])

        ts = host_data.get("tailscale", {})
        ts_by_port: dict[int, list[dict[str, Any]]] = {}
        for r in ts.get("routes", []):
            if r.get("port"):
                ts_by_port.setdefault(r["port"], []).append(r)

        timer_by_target: dict[str, dict[str, Any]] = {
            t["activates"]: t for t in host_data.get("timers", []) if t.get("activates")
        }

        claimed_pids: set[int] = set()
        for p in processes:
            args = p.get("args", "")
            if any(x in args for x in ("containerd-shim", "docker-proxy", "sshd-session:", "sshd: /usr/sbin/sshd", "bash -s", "ps -eo pid,ppid")):
                claimed_pids.add(p["pid"])

        probe_targets: dict[str, str] = {}
        items: list[dict[str, Any]] = []
        anomalies: list[dict[str, Any]] = []

        # 1. Docker containers
        docker_project_dirs: set[str] = set()
        for c in containers:
            name = c["name"]
            status = c.get("status", "unknown")
            state_text = c.get("state_text", "")
            ports = c.get("ports", [])
            host_ports: list[int] = []
            for ps_str in ports:
                m = re.search(r":(\d+)->", ps_str) or re.match(r"^(\d+)->", ps_str)
                if m:
                    host_ports.append(int(m.group(1)))

            access_urls: list[str] = []
            for hp in host_ports:
                for tr in ts_by_port.get(hp, []):
                    tag = " (Funnel)" if tr.get("funnel") else ""
                    access_urls.append(f"{tr['url']}{tag}")

            sid = f"docker:{name}"
            if name == "mi9-dashboard":
                probe_targets[sid] = "http://127.0.0.1:8000/api/health"

            if status == "running":
                st, reason = ("error", f"Docker unhealthy ({state_text})") if "unhealthy" in state_text.lower() else ("healthy", f"Container attivo ({state_text})")
            elif status in {"restarting", "dead"}:
                st, reason = "error", f"Container in errore ({state_text})"
            else:
                st, reason = "inactive", f"Container fermo ({state_text})"

            manageable = name not in _PROTECTED_DOCKER
            actions = ["restart", "stop"] if (manageable and status == "running") else (["start"] if manageable else [])

            if name in {"aiostreams", "aiostreams-public-proxy"}:
                docker_project_dirs.add("aiostreams")
            if name in {"jackett", "torrentio-corsaro-blu"}:
                docker_project_dirs.add("torrentio-corsaro-blu")

            items.append(
                _make_item(
                    sid=sid,
                    name=name,
                    display_name=name,
                    source="docker",
                    category=_categorize(name, c.get("image", ""), "docker"),
                    state=st,
                    health_reason=reason,
                    description=f"Image: {c.get('image', '')}",
                    cpu_percent=float(c.get("cpu_percent") or 0.0),
                    mem_mb=float(c.get("mem_mb") or 0.0),
                    ports=ports,
                    access_urls=access_urls,
                    manageable=manageable,
                    allowed_actions=actions,
                    target=name,
                    scope="docker",
                )
            )

        # 2. User systemd services
        settings = get_settings()
        allowed_pats = [p.strip() for p in settings.allowed_systemd_units.split(",") if p.strip()]
        user_units_by_name: dict[str, dict[str, Any]] = {}
        for u in host_data.get("user_units", []):
            unit = u["unit"]
            user_units_by_name[unit] = u
            active = u.get("active", "inactive")
            sub = u.get("sub", "dead")
            main_pid = u.get("main_pid", 0)
            cpu_pct, tree_mem, tree_pids = _compute_tree_stats(main_pid, by_ppid, by_pid)
            claimed_pids.update(tree_pids)
            mem_mb = tree_mem if tree_mem > 0 else round(u.get("memory_bytes", 0) / (1024 * 1024), 1)
            uptime_s = by_pid[main_pid]["etimes"] if main_pid in by_pid else None

            unit_ports: list[str] = []
            access_urls: list[str] = []
            for tpid in tree_pids:
                for pnum in ports_by_pid.get(tpid, []):
                    unit_ports.append(f"127.0.0.1:{pnum}")
                    for tr in ts_by_port.get(pnum, []):
                        access_urls.append(tr["url"])

            sid = f"systemd_user:{unit}"
            if unit == "gocker.service":
                if "127.0.0.1:8000" not in unit_ports:
                    unit_ports.append("127.0.0.1:8000")
                for tr in ts_by_port.get(8000, []):
                    if tr["url"] not in access_urls:
                        access_urls.append(tr["url"])

            st, st_label, reason = _classify_systemd_unit(u, timer_by_target.get(unit))
            if active == "active" and sub == "running":
                if unit == "phase7-shadow.service":
                    p7 = host_data.get("log_tails", {}).get("phase7")
                    if p7 and p7["age_s"] > 900:
                        st, st_label, reason = "degraded", "Degradato", f"Esperimento con log fermo da {p7['age_s']}s"
                    else:
                        st, st_label, reason = "experiment", "Esperimento", "Esperimento shadow attivo (Playwright + daemon)"


            is_allowed = any(fnmatch.fnmatch(unit, pat) for pat in allowed_pats) if allowed_pats else True
            actions = ["restart", "stop"] if (is_allowed and active == "active") else (["start"] if is_allowed else [])

            items.append(
                _make_item(
                    sid=sid,
                    name=unit,
                    display_name=unit.replace(".service", ""),
                    source="systemd_user",
                    category=_categorize(unit, u.get("description", ""), "systemd_user"),
                    state=st,
                    state_label=st_label,
                    health_reason=reason,
                    description=u.get("description", ""),
                    cpu_percent=cpu_pct,
                    mem_mb=mem_mb,
                    pid=main_pid or None,
                    uptime_seconds=uptime_s,
                    last_activity=u.get("started_at") or u.get("exited_at") or None,
                    ports=sorted(set(unit_ports)),
                    access_urls=sorted(set(access_urls)),
                    manageable=is_allowed,
                    allowed_actions=actions,
                    target=unit,
                    scope="user",
                )
            )

        # 3. System systemd services
        sys_units_by_name: dict[str, dict[str, Any]] = {}
        for u in host_data.get("system_units", []):
            unit = u["unit"]
            sys_units_by_name[unit] = u
            main_pid = u.get("main_pid", 0)
            cpu_pct, tree_mem, tree_pids = _compute_tree_stats(main_pid, by_ppid, by_pid)
            claimed_pids.update(tree_pids)
            mem_mb = tree_mem if tree_mem > 0 else round(u.get("memory_bytes", 0) / (1024 * 1024), 1)
            uptime_s = by_pid[main_pid]["etimes"] if main_pid in by_pid else None
            st, st_label, reason = _classify_systemd_unit(u, timer_by_target.get(unit))

            items.append(
                _make_item(
                    sid=f"systemd_system:{unit}",
                    name=unit,
                    display_name=unit.replace(".service", ""),
                    source="systemd_system",
                    category=_categorize(unit, u.get("description", ""), "systemd_system"),
                    state=st,
                    state_label=st_label,
                    health_reason=reason,
                    description=u.get("description", ""),
                    cpu_percent=cpu_pct,
                    mem_mb=mem_mb,
                    pid=main_pid or None,
                    uptime_seconds=uptime_s,
                    last_activity=u.get("started_at") or u.get("exited_at") or None,
                    target=unit,
                    scope="system",
                )
            )

        # 4. Standalone / Unmanaged / Future bots & scripts + tmux/screen
        local_probes = dict(host_data.get("local_probes") or {})
        for p in processes:
            pid = p["pid"]
            if pid in claimed_pids or p.get("in_container") or not _is_standalone_script_or_bot(p):
                continue
            args = p.get("args", "")
            comm = p.get("comm", "")
            low = f"{comm} {args}".lower()
            p_ports = [f"127.0.0.1:{pn}" for pn in ports_by_pid.get(pid, [])]
            access_urls = []
            extra_probe = None
            for pn in ports_by_pid.get(pid, []):
                for tr in ts_by_port.get(pn, []):
                    access_urls.append(tr["url"])
                if f"port:{pn}" in local_probes:
                    extra_probe = local_probes[f"port:{pn}"]

            is_dup_opencode = "opencode serve --service" in low
            if is_dup_opencode:
                st, st_label = "degraded", "Degradato"
                reason = "Processo duplicato fuori da systemd"
                anomalies.append({
                    "id": f"dup-proc-{pid}",
                    "severity": "warning",
                    "title": f"Processo duplicato: {comm} (PID {pid})",
                    "detail": f"'{args[:100]}' attivo al di fuori di opencode-server.service",
                })
            elif extra_probe and extra_probe.get("ok"):
                st, st_label = "healthy", "Attivo"
                reason = f"Processo autonomo rilevato · {extra_probe['detail']}"
            else:
                st, st_label = "experiment", "Esperimento"
                reason = "Script/bot autonomo rilevato automaticamente"

            items.append(
                _make_item(
                    sid=f"process:{pid}",
                    name=f"{comm} ({pid})",
                    display_name="OpenCode (istanza duplicata)" if is_dup_opencode else (args.split("/")[-1][:40] if "/" in args else comm),
                    source="process",
                    category=_categorize(comm, args, "process"),
                    state=st,
                    state_label=st_label,
                    health_reason=reason,
                    description=args[:160],
                    cpu_percent=p["cpu"],
                    mem_mb=p["mem_mb"],
                    pid=pid,
                    uptime_seconds=p["etimes"],
                    ports=p_ports,
                    access_urls=sorted(set(access_urls)),
                    target=str(pid),
                    scope="process",
                )
            )

        for tm in host_data.get("tmux", []):
            sname = tm.split(":", 1)[0]
            items.append(
                _make_item(
                    sid=f"tmux:{sname}",
                    name=f"tmux:{sname}",
                    display_name=f"tmux ({sname})",
                    source="process",
                    category="esperimenti",
                    state="experiment",
                    state_label="Sessione tmux",
                    health_reason=tm,
                    description="Sessione tmux attiva in background",
                    target=sname,
                    scope="tmux",
                )
            )

        # 5. Dormant filesystem Compose/bot projects
        for proj in host_data.get("projects", []):
            pname = proj["name"]
            if pname in docker_project_dirs or pname == "amazon-discovery-lab":
                continue
            items.append(
                _make_item(
                    sid=f"project:{pname}",
                    name=pname,
                    display_name=pname,
                    source="project",
                    category=_categorize(pname, proj["path"], "project"),
                    state="inactive",
                    health_reason="Stack/progetto su disco non in esecuzione" if proj.get("has_compose") else "Progetto/bot su disco",
                    description=proj["path"],
                    target=pname,
                    scope="project",
                )
            )

        # 6. Scheduled tasks (Timers + Cron)
        scheduled_tasks: list[dict[str, Any]] = []
        for t in host_data.get("timers", []):
            target_u = sys_units_by_name.get(t["activates"]) or user_units_by_name.get(t["activates"])
            if target_u and (target_u.get("result") == "failed" or int(target_u.get("exit_status") or 0) != 0):
                t_state, t_label = "error", "Errore"
            elif t.get("active") == "active":
                t_state, t_label = "healthy", "Attivo (OK)"
            else:
                t_state, t_label = "inactive", "Inattivo"
            scheduled_tasks.append(
                {
                    "id": f"timer:{t['scope']}:{t['unit']}",
                    "name": t["unit"],
                    "kind": f"systemd-timer ({t['scope']})",
                    "schedule": t["activates"],
                    "next_run": t.get("next_run") or "-",
                    "last_run": t.get("last_run") or "-",
                    "state": t_state,
                    "state_label": t_label,
                    "target": t["activates"],
                    "scope": t["scope"],
                }
            )
        for idx, cr in enumerate(host_data.get("cron", [])):
            cmd = cr["command"]
            st, s_label, note = "healthy", "Attivo", "Cron attivo"
            if "healthcheck.sh" in cmd:
                ai_h = host_data.get("log_tails", {}).get("ai_health")
                if ai_h and ai_h.get("lines") and "opencode= |" in ai_h["lines"][-1]:
                    st, s_label = "degraded", "Degradato"
                    note = "Stato user systemd vuoto in cron (manca XDG_RUNTIME_DIR)"
                    anomalies.append({
                        "id": "cron-healthcheck-xdg",
                        "severity": "warning",
                        "title": "ai-infra/healthcheck.sh in cron non legge servizi --user",
                        "detail": "La colonna opencode= risulta vuota in health.log",
                    })
            scheduled_tasks.append(
                {
                    "id": f"cron:{idx}",
                    "name": re.split(r"\s*(?:>>?|2>&1|\||&&)\s*", cmd)[0].strip().split("/")[-1].split()[0],
                    "kind": "cron",
                    "schedule": cr["schedule"],
                    "next_run": "Secondo cron",
                    "last_run": note,
                    "state": st,
                    "state_label": s_label,
                    "target": cmd,
                    "scope": "cron",
                }
            )

        # Parallel active HTTP health probes (in-container + host loopback)
        probe_map = dict(local_probes)
        if probe_targets:
            sem = asyncio.Semaphore(8)
            async with httpx.AsyncClient(timeout=1.5) as client:
                keys = list(probe_targets.keys())
                results = await asyncio.gather(*[_probe_http(client, sem, probe_targets[k]) for k in keys])
                probe_map.update(dict(zip(keys, results)))
        for item in items:
            pr = probe_map.get(item["id"])
            if not pr:
                continue
            if pr["ok"]:
                item["health_reason"] = f"{item['health_reason']} · {pr['detail']}"
            elif item["state"] in {"healthy", "experiment"}:
                item["state"] = "error" if item["source"] == "docker" else "degraded"
                item["state_label"] = _STATE_LABELS[item["state"]]
                item["health_reason"] = f"Processo presente ma {pr['detail']}"

        summary = {
            "total": len(items),
            "healthy": sum(1 for i in items if i["state"] == "healthy"),
            "error": sum(1 for i in items if i["state"] == "error"),
            "inactive": sum(1 for i in items if i["state"] == "inactive"),
            "degraded": sum(1 for i in items if i["state"] == "degraded"),
            "experiment": sum(1 for i in items if i["state"] == "experiment"),
        }

        payload = {
            "timestamp": utc_now_iso(),
            "mode": "live",
            "categories": CATEGORIES,
            "summary": summary,
            "tailscale": ts,
            "scheduled_tasks": scheduled_tasks,
            "anomalies": anomalies,
            "services": items,
        }
        _cache_payload = payload
        _cache_at = time.monotonic()
        return dict(payload)


async def get_service_logs(service_id: str, lines: int = 120) -> dict[str, Any]:
    kind, target = _validate_service_id(service_id)
    n_lines = max(10, min(500, int(lines)))
    if is_demo_mode():
        return {"id": service_id, "lines": [f"[DEMO] Log di {service_id} ({n_lines} righe max)"]}

    if kind == "docker":
        res = await asyncio.to_thread(docker_service.get_container_logs, target, n_lines)
        return {"id": service_id, "lines": res.get("lines", [])}
    if kind == "systemd_user":
        file_map = {
            "phase7-shadow.service": "/home/ersi/ai-infra/projects/amazon-discovery-lab/phase7/logs/daemon.log",
            "amazon-discovery-monitor.service": "/home/ersi/ai-infra/projects/amazon-discovery-lab/phase2/logs/monitor.log",
        }
        if target in file_map:
            rc, out, _ = await ssh_service.exec_ssh_command(f"tail -n {n_lines} {shlex.quote(file_map[target])} 2>/dev/null || true")
            if rc == 0 and out.strip():
                return {"id": service_id, "lines": out.splitlines()}
        res = await processes_service.get_systemd_logs(target, lines=n_lines, scope="user")
        return {"id": service_id, "lines": res.get("lines", [])}
    if kind == "systemd_system":
        if target == "homeserver-healthcheck.service":
            rc, out, _ = await ssh_service.exec_ssh_command(f"tail -n {n_lines} /var/log/homeserver-health.log 2>/dev/null || true")
            if rc == 0 and out.strip():
                return {"id": service_id, "lines": out.splitlines()}
        res = await processes_service.get_systemd_logs(target, lines=n_lines, scope="system")
        return {"id": service_id, "lines": res.get("lines", [])}
    raise KeyError(f"Log non disponibili per {service_id}")


async def perform_service_action(service_id: str, action: str) -> dict[str, Any]:
    if action not in {"start", "stop", "restart"}:
        raise ValueError(f"Azione non supportata: {action}")
    kind, target = _validate_service_id(service_id)
    if kind == "docker":
        if target in _PROTECTED_DOCKER and action == "stop":
            raise PermissionError(f"Container protetto '{target}': arresto bloccato")
        res = await asyncio.to_thread(docker_service.container_action, target, action)
        invalidate_cache()
        return {"ok": True, "id": service_id, "action": action, "detail": res}
    if kind == "systemd_user":
        if target.lower() in _PROTECTED_SYSTEMD and action == "stop":
            raise PermissionError(f"Servizio critico '{target}': arresto bloccato")
        res = await processes_service.control_systemd_service(target, action, scope="user")
        invalidate_cache()
        return {"ok": True, "id": service_id, "action": action, "detail": res}
    raise PermissionError(f"Il servizio '{service_id}' è in sola lettura o richiede privilegi host")
