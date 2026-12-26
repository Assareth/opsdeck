"""Isolated workload runtime service.

Runs script workloads in a dedicated, non-privileged container/process boundary.
Controlled by the main OpsDeck app over an authenticated internal HTTP API.
No database, SSH keys, Docker socket or host /proc /sys mounts are required here.

Per-workload enforcement:
- filesystem/process isolation via Linux Landlock (project root + private tmp only);
- CPU quota via userspace throttling (SIGSTOP/SIGCONT) plus CPU affinity ceiling;
- RAM limit via RLIMIT_AS where applicable (Python/POSIX) and RSS watchdog kills;
- sanitized environment (never inherits runner token or main process secrets).
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel

from .runner_sandbox import landlock_abi

try:  # lightweight redaction if full app security module is available
    from app.security import redact_secrets
except Exception:  # pragma: no cover - defensive fallback

    def redact_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
        return text


app = FastAPI(title="OpsDeck Isolated Runner", docs_url=None, redoc_url=None, openapi_url=None)

_WORKLOAD_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_PYTHON_EXE_RE = re.compile(r"^python3(\.\d+)?(\.exe)?$")
_ALLOWED_EXECUTABLES = {
    "python",
    "python3",
    "python.exe",
    "python3.exe",
    "node",
    "node.exe",
    "npm",
    "npm.cmd",
    "npx",
    "npx.cmd",
}
_MAX_LOG_BYTES = 10 * 1024 * 1024
_TAIL_READ_BYTES = 131072
_MAX_ARGS = 64
_MONITOR_INTERVAL = 0.05
_SANDBOX_SCRIPT = Path(__file__).with_name("runner_sandbox.py")
_FORBIDDEN_ENV_PREFIXES = ("OPSDECK_RUNNER_",)
_PR_SET_DUMPABLE = 4


class StartRequest(BaseModel):
    argv: list[str]
    cwd: str
    env: dict[str, str] = {}
    resource_limits: dict[str, Any] = {}


class JobRequest(StartRequest):
    timeout_s: int = 180


class ProbeRequest(BaseModel):
    url: str
    allowed_ports: list[int] = []


@dataclass
class _Workload:
    proc: subprocess.Popen[bytes]
    project_root: Path
    tmp_dir: Path
    mem_mb: int
    cpus: float
    log_path: Path
    stop_event: threading.Event = field(default_factory=threading.Event)
    tracked_pids: set[int] = field(default_factory=set)
    monitor: threading.Thread | None = None
    cleanup_tmp: bool = True


_procs_lock = threading.RLock()
_procs: dict[str, _Workload] = {}
_job_semaphore = threading.BoundedSemaphore(2)


def _expected_token() -> str:
    return os.environ.get("OPSDECK_RUNNER_TOKEN", "").strip()


def require_runner_token(x_runner_token: str = Header(default="", alias="X-Runner-Token")) -> None:
    expected = _expected_token()
    if not expected:
        raise HTTPException(status_code=503, detail="Runner token non configurato")
    if not hmac_compare(x_runner_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Runner token non valido")


def hmac_compare(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(a, b)


def _disable_runner_dumpable() -> None:
    """Protect runner memory/environ from same-UID workloads (best-effort)."""
    if os.name != "posix":
        return
    try:
        ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0)
    except Exception:
        pass


def _validate_workload_id(workload_id: str) -> str:
    if not _WORKLOAD_ID_RE.match(workload_id):
        raise HTTPException(status_code=400, detail="workload_id non valido")
    return workload_id


def _projects_root() -> Path:
    root = Path(os.environ.get("OPSDECK_RUNNER_PROJECTS_DIR", "/srv/projects")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _tmp_root() -> Path:
    root = Path(os.environ.get("OPSDECK_RUNNER_TMP_DIR", "/tmp/opsdeck-runner")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        # Owner-only private tmp root; execute bit is required to traverse the directory.
        os.chmod(root, 0o700)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    except OSError:
        pass
    return root


def _logs_dir() -> Path:
    d = Path(os.environ.get("OPSDECK_RUNNER_LOG_DIR", "/tmp/opsdeck-runner-logs")).resolve()
    d.mkdir(parents=True, exist_ok=True)
    try:
        # Owner-only directory for workload logs; execute bit is required to traverse a directory.
        os.chmod(d, 0o700)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
    except OSError:
        pass
    return d


def _log_path(workload_id: str) -> Path:
    return _logs_dir() / f"{workload_id}.log"


def _rotate_log(path: Path) -> None:
    try:
        if path.exists() and path.stat().st_size > _MAX_LOG_BYTES:
            rotated = path.with_suffix(".log.1")
            rotated.unlink(missing_ok=True)
            path.replace(rotated)
    except OSError:
        pass


def _project_root_for(cwd: Path, root: Path) -> Path:
    try:
        rel = cwd.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Working directory fuori dalla root progetti") from exc
    if not rel.parts:
        raise HTTPException(status_code=403, detail="Working directory non valida (root progetti)")
    return (root / rel.parts[0]).resolve()


def _validate_request(req: StartRequest) -> tuple[list[str], Path, Path, dict[str, str], int, float]:
    root = _projects_root()
    cwd = Path(req.cwd).resolve()
    if not cwd.is_relative_to(root) or not cwd.is_dir():
        raise HTTPException(status_code=403, detail="Working directory fuori dalla root progetti")
    project_root = _project_root_for(cwd, root)
    if not req.argv or len(req.argv) > _MAX_ARGS:
        raise HTTPException(status_code=400, detail="argv non valido")
    argv: list[str] = []
    for arg in req.argv:
        text = str(arg)
        if "\x00" in text or len(text) > 8192:
            raise HTTPException(status_code=400, detail="argomento non valido")
        argv.append(text)
    exe = Path(argv[0])
    exe_name = exe.name.lower()
    if exe_name not in _ALLOWED_EXECUTABLES and not _PYTHON_EXE_RE.match(exe_name):
        try:
            resolved_exe = exe.resolve()
        except OSError as exc:
            raise HTTPException(status_code=400, detail="eseguibile non valido") from exc
        if not resolved_exe.is_relative_to(root):
            raise HTTPException(status_code=403, detail="Eseguibile non consentito")
    # Reject absolute path arguments outside the projects root (including --opt=/path forms).
    for arg in argv[1:]:
        candidates: list[str] = []
        if arg.startswith("/"):
            candidates.append(arg)
        if "=" in arg:
            value = arg.split("=", 1)[1]
            if value.startswith("/"):
                candidates.append(value)
        for candidate in candidates:
            try:
                if not Path(candidate).resolve().is_relative_to(root):
                    raise HTTPException(status_code=403, detail="Argomento fuori dalla root progetti")
            except OSError:
                continue

    if len(req.env) > 200:
        raise HTTPException(status_code=400, detail="Troppe variabili ambiente")
    env: dict[str, str] = {}
    for k, v in req.env.items():
        key = str(k)
        val = str(v)
        if not key or len(key) > 128 or "\x00" in key or "=" in key:
            raise HTTPException(status_code=400, detail="Nome variabile ambiente non valido")
        if key.upper().startswith(_FORBIDDEN_ENV_PREFIXES):
            raise HTTPException(status_code=400, detail="Variabile ambiente riservata al runner")
        if len(val) > 16384 or "\x00" in val:
            raise HTTPException(status_code=400, detail="Valore variabile ambiente non valido")
        env[key] = val
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env.setdefault("LANG", "C.UTF-8")
    env.setdefault("PYTHONUNBUFFERED", "1")
    env["HOME"] = str(cwd)

    try:
        mem_mb = int((req.resource_limits or {}).get("mem_mb") or 512)
    except (TypeError, ValueError):
        mem_mb = 512
    mem_mb = max(32, min(4096, mem_mb))
    try:
        cpus = float((req.resource_limits or {}).get("cpus") or 0.75)
    except (TypeError, ValueError):
        cpus = 0.75
    cpus = max(0.1, min(8.0, cpus))
    # Enforce per-process memory bounds for interpreters that don't reserve huge VA space.
    if exe_name.startswith("node") or exe_name.startswith("npm"):
        node_opts = env.get("NODE_OPTIONS", "")
        flag = f"--max-old-space-size={max(64, int(mem_mb * 0.75))}"
        if "--max-old-space-size" not in node_opts:
            env["NODE_OPTIONS"] = (node_opts + " " + flag).strip()
    else:
        env.setdefault("_OPSDECK_MEM_MB", str(mem_mb))
    env.setdefault("_OPSDECK_CPU_LIMIT", str(cpus))
    return argv, cwd, project_root, env, mem_mb, cpus


def _cpu_affinity_cores(workload_id: str, cpus: float) -> list[int] | None:
    """Hard ceiling on CPU parallelism per workload by pinning it to ceil(cpus) allowed CPUs."""
    try:
        available = sorted(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        available = list(range(os.cpu_count() or 1))
    if not available:
        return None
    try:
        wanted = max(1, min(len(available), math.ceil(float(cpus))))
    except (TypeError, ValueError):
        wanted = 1
    if wanted >= len(available):
        return available
    start = sum(ord(ch) for ch in workload_id) % len(available)
    return [available[(start + i) % len(available)] for i in range(wanted)]


def _read_proc_table() -> dict[int, tuple[int, int, int, int]]:
    """pid -> (ppid, pgrp, cpu_ticks_total, rss_pages)."""
    table: dict[int, tuple[int, int, int, int]] = {}
    try:
        entries = os.listdir("/proc")
    except OSError:
        return table
    for name in entries:
        if not name.isdigit():
            continue
        try:
            raw = Path(f"/proc/{name}/stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        pos = raw.rfind(")")
        if pos < 0:
            continue
        fields = raw[pos + 2 :].split()
        if len(fields) < 22:
            continue
        try:
            ppid = int(fields[1])
            pgrp = int(fields[2])
            ticks = int(fields[11]) + int(fields[12]) + int(fields[13]) + int(fields[14])
            rss = int(fields[21])
        except ValueError:
            continue
        table[int(name)] = (ppid, pgrp, ticks, rss)
    return table


def _collect_tree(root_pid: int, tracked: set[int], table: dict[int, tuple[int, int, int, int]]) -> set[int]:
    pids = {pid for pid in tracked if pid in table}
    if root_pid in table:
        pids.add(root_pid)
    changed = True
    while changed:
        changed = False
        for pid, (ppid, pgrp, _, _) in table.items():
            if pid in pids:
                continue
            if ppid in pids or pgrp == root_pid:
                pids.add(pid)
                changed = True
    tracked.update(pids)
    return pids


def _signal_pids(pids: set[int], sig: int) -> None:
    for pid in list(pids):
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def _append_log(path: Path, line: str) -> None:
    try:
        with open(path, "a", encoding="utf-8", errors="replace") as fh:
            fh.write(line.rstrip("\n") + "\n")
    except OSError:
        pass


def _safe_rmtree(path: Path) -> None:
    try:
        shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def _monitor_loop(workload_id: str, state: _Workload) -> None:
    """Enforce CPU quota, aggregate RSS memory ceiling and clean up descendants/tmp."""
    clk = os.sysconf("SC_CLK_TCK")
    page = os.sysconf("SC_PAGE_SIZE")
    root_pid = state.proc.pid
    state.tracked_pids.add(root_pid)
    started = time.monotonic()
    last_ticks = 0
    cpu_offset = 0.0
    total_cpu = 0.0
    stopped = False
    burst = max(0.05, min(0.25, state.cpus * 0.2))
    mem_limit_kb = state.mem_mb * 1024
    try:
        while not state.stop_event.is_set():
            if state.proc.poll() is not None:
                break
            table = _read_proc_table()
            pids = _collect_tree(root_pid, state.tracked_pids, table)
            if not pids:
                time.sleep(_MONITOR_INTERVAL)
                continue
            ticks = sum(table[pid][2] for pid in pids if pid in table)
            if ticks < last_ticks:
                cpu_offset += (last_ticks - ticks) / clk
            last_ticks = ticks
            total_cpu = max(total_cpu, cpu_offset + ticks / clk)
            rss_kb = sum(table[pid][3] for pid in pids if pid in table) * page // 1024
            if rss_kb > mem_limit_kb:
                _append_log(
                    state.log_path,
                    f"[runner-monitor] Limite memoria superato ({rss_kb // 1024} MB > {state.mem_mb} MB): workload terminato",
                )
                _signal_pids(pids, signal.SIGKILL)
                try:
                    os.killpg(root_pid, signal.SIGKILL)
                except OSError:
                    pass
                break
            elapsed = time.monotonic() - started
            allowed = state.cpus * elapsed
            if not stopped and total_cpu > allowed + burst:
                _signal_pids(pids, signal.SIGSTOP)
                stopped = True
            elif stopped and total_cpu <= allowed:
                _signal_pids(pids, signal.SIGCONT)
                stopped = False
            time.sleep(_MONITOR_INTERVAL)
    finally:
        # Terminate leftover children if the main process exited on its own.
        if not state.stop_event.is_set():
            table = _read_proc_table()
            leftover = {pid for pid in state.tracked_pids if pid in table and pid != root_pid}
            if leftover:
                _signal_pids(leftover, signal.SIGCONT)
                _signal_pids(leftover, signal.SIGTERM)
                time.sleep(0.2)
                table = _read_proc_table()
                leftover = {pid for pid in state.tracked_pids if pid in table and pid != root_pid}
                _signal_pids(leftover, signal.SIGKILL)
        if state.cleanup_tmp:
            _safe_rmtree(state.tmp_dir)


def _terminate_proc_tree(state: _Workload) -> int | None:
    proc = state.proc
    if proc.poll() is not None:
        if state.cleanup_tmp:
            _safe_rmtree(state.tmp_dir)
        return proc.returncode
    state.stop_event.set()
    table = _read_proc_table()
    pids = {pid for pid in state.tracked_pids if pid in table} | {proc.pid}
    pids |= {pid for pid, (ppid, pgrp, _, _) in table.items() if pgrp == proc.pid or ppid == proc.pid}
    _signal_pids(pids, signal.SIGCONT)
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except OSError:
        proc.terminate()
    _signal_pids(pids, signal.SIGTERM)
    try:
        rc = proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()
        _signal_pids(pids, signal.SIGKILL)
        try:
            rc = proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            rc = None
    if state.cleanup_tmp:
        _safe_rmtree(state.tmp_dir)
    return rc


def _read_tail(path: Path, max_bytes: int = 65536) -> str:
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
            return fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _kill_job_group(proc: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGCONT)
    except OSError:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except OSError:
        proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def _run_job(req: JobRequest) -> dict[str, Any]:
    abi = landlock_abi()
    if abi < 6:
        raise HTTPException(
            status_code=503,
            detail=f"Isolamento Landlock ABI >= 6 non disponibile (rilevato {abi})",
        )
    argv, cwd, project_root, env, mem_mb, cpus = _validate_request(req)
    timeout_s = max(1, min(300, int(req.timeout_s or 180)))
    if not _job_semaphore.acquire(timeout=5):
        raise HTTPException(status_code=429, detail="Troppi job di build in esecuzione")
    tmp_dir = _tmp_root() / f"job-{uuid.uuid4().hex[:12]}"
    try:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            # Owner-only private tmp dir for this job; execute bit is required to traverse it.
            os.chmod(tmp_dir, 0o700)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
        except OSError:
            pass
        env["TMPDIR"] = str(tmp_dir)
        env["TEMP"] = str(tmp_dir)
        env["TMP"] = str(tmp_dir)
        env["HOME"] = str(tmp_dir)
        env["XDG_CACHE_HOME"] = str(tmp_dir / "cache")
        env.setdefault("PIP_NO_CACHE_DIR", "1")
        env.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
        env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
        env.setdefault("npm_config_update_notifier", "false")
        env.setdefault("npm_config_fund", "false")
        env.setdefault("npm_config_audit", "false")
        env["npm_config_cache"] = str(tmp_dir / "npm-cache")
        cpu_cores = _cpu_affinity_cores(f"job-{uuid.uuid4().hex[:8]}", cpus)
        sandbox_cfg = {
            "argv": argv,
            "project_root": str(project_root),
            "tmp_dir": str(tmp_dir),
            "mem_mb": mem_mb,
            "cpu_cores": cpu_cores or [],
        }
        wrapper_argv = [sys.executable, str(_SANDBOX_SCRIPT), json.dumps(sandbox_cfg)]
        out_path = tmp_dir / "stdout.log"
        err_path = tmp_dir / "stderr.log"
        log_path = tmp_dir / "monitor.log"
        with open(out_path, "wb") as out_fh, open(err_path, "wb") as err_fh:
            proc = subprocess.Popen(
                wrapper_argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out_fh,
                stderr=err_fh,
                start_new_session=True,
            )
        state = _Workload(
            proc=proc,
            project_root=project_root,
            tmp_dir=tmp_dir,
            mem_mb=mem_mb,
            cpus=cpus,
            log_path=log_path,
            cleanup_tmp=False,
        )
        monitor = threading.Thread(target=_monitor_loop, args=(f"job-{uuid.uuid4().hex[:8]}", state), daemon=True)
        state.monitor = monitor
        monitor.start()
        timed_out = False
        try:
            rc = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            state.stop_event.set()
            _kill_job_group(proc)
            rc = 124
        monitor.join(timeout=1.0)
        stdout = _read_tail(out_path)
        stderr = _read_tail(err_path)
        monitor_log = _read_tail(log_path)
        if monitor_log.strip():
            stderr = (stderr.rstrip() + "\n" + monitor_log.strip()).strip()
        return {
            "ok": rc == 0,
            "rc": rc,
            "stdout": redact_secrets(stdout),
            "stderr": redact_secrets(stderr),
            "timed_out": timed_out,
        }
    finally:
        _safe_rmtree(tmp_dir)
        _job_semaphore.release()


@app.get("/health")
def health() -> dict[str, Any]:
    with _procs_lock:
        active = sum(1 for st in _procs.values() if st.proc.poll() is None)
    return {"ok": True, "service": "opsdeck-runner", "landlock_abi": landlock_abi(), "active": active}


@app.post("/workloads/{workload_id}/start", dependencies=[Depends(require_runner_token)])
def start_workload(workload_id: str, req: StartRequest) -> dict[str, Any]:
    wid = _validate_workload_id(workload_id)
    abi = landlock_abi()
    if abi < 6:
        raise HTTPException(
            status_code=503,
            detail=f"Isolamento Landlock ABI >= 6 non disponibile (rilevato {abi})",
        )
    argv, cwd, project_root, env, mem_mb, cpus = _validate_request(req)
    _disable_runner_dumpable()
    cpu_cores = _cpu_affinity_cores(wid, cpus)
    with _procs_lock:
        old = _procs.get(wid)
        if old is not None and old.proc.poll() is None:
            return {"ok": True, "pid": old.proc.pid, "already_running": True}
        if old is not None:
            _safe_rmtree(old.tmp_dir)
        log_path = _log_path(wid)
        _rotate_log(log_path)
        tmp_dir = _tmp_root() / wid
        _safe_rmtree(tmp_dir)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            # Owner-only private tmp dir for this workload; execute bit is required to traverse it.
            os.chmod(tmp_dir, 0o700)  # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions
        except OSError:
            pass
        env["TMPDIR"] = str(tmp_dir)
        env["TEMP"] = str(tmp_dir)
        env["TMP"] = str(tmp_dir)
        sandbox_cfg = {
            "argv": argv,
            "project_root": str(project_root),
            "tmp_dir": str(tmp_dir),
            "mem_mb": mem_mb,
            "cpu_cores": cpu_cores or [],
        }
        wrapper_argv = [sys.executable, str(_SANDBOX_SCRIPT), json.dumps(sandbox_cfg)]
        log_fh = open(log_path, "ab")
        try:
            log_fh.write(
                f"[{time.strftime('%Y-%m-%dT%H:%M:%S%z')}] Avvio workload isolato ({project_root.name}): {' '.join(argv)}\n".encode(
                    "utf-8", errors="replace"
                )
            )
            log_fh.flush()
            proc = subprocess.Popen(
                wrapper_argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            _safe_rmtree(tmp_dir)
            raise HTTPException(status_code=500, detail=f"Avvio workload fallito: {redact_secrets(str(exc))}") from exc
        finally:
            log_fh.close()
        state = _Workload(
            proc=proc,
            project_root=project_root,
            tmp_dir=tmp_dir,
            mem_mb=mem_mb,
            cpus=cpus,
            log_path=log_path,
        )
        monitor = threading.Thread(target=_monitor_loop, args=(wid, state), name=f"monitor-{wid}", daemon=True)
        state.monitor = monitor
        _procs[wid] = state
        monitor.start()
        return {"ok": True, "pid": proc.pid}


@app.get("/workloads/{workload_id}/status", dependencies=[Depends(require_runner_token)])
def workload_status(workload_id: str) -> dict[str, Any]:
    wid = _validate_workload_id(workload_id)
    with _procs_lock:
        state = _procs.get(wid)
    if state is None:
        return {"alive": False, "rc": None}
    rc = state.proc.poll()
    return {"alive": rc is None, "rc": rc}


@app.post("/workloads/{workload_id}/stop", dependencies=[Depends(require_runner_token)])
def stop_workload(workload_id: str) -> dict[str, Any]:
    wid = _validate_workload_id(workload_id)
    with _procs_lock:
        state = _procs.pop(wid, None)
    if state is None:
        return {"stopped": False, "rc": None}
    rc = _terminate_proc_tree(state)
    return {"stopped": True, "rc": rc}


@app.get("/workloads/{workload_id}/logs", dependencies=[Depends(require_runner_token)])
def workload_logs(workload_id: str, tail: int = Query(default=120, ge=1, le=2000)) -> dict[str, Any]:
    wid = _validate_workload_id(workload_id)
    path = _log_path(wid)
    if not path.exists():
        return {"lines": []}
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            if size > _TAIL_READ_BYTES:
                fh.seek(size - _TAIL_READ_BYTES)
                chunk = fh.read()
                lines = chunk.decode("utf-8", errors="replace").splitlines()
                lines = lines[1:] if len(lines) > 1 else lines
            else:
                lines = fh.read().decode("utf-8", errors="replace").splitlines()
        return {"lines": [redact_secrets(line) for line in lines[-tail:] if line.strip()]}
    except OSError:
        return {"lines": []}


@app.post("/jobs/run", dependencies=[Depends(require_runner_token)])
def run_job(req: JobRequest) -> dict[str, Any]:
    """Run a bounded preparation/build command inside the same Landlock sandbox as workloads."""
    return _run_job(req)


@app.post("/probe", dependencies=[Depends(require_runner_token)])
def probe(req: ProbeRequest) -> dict[str, Any]:
    """HTTP health probe executed from the runner network namespace (for loopback-bound scripts)."""
    parsed = urllib.parse.urlparse(req.url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL di probe non valido")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Credenziali nell'URL di probe non consentite")
    host = parsed.hostname.lower().rstrip(".")
    if host not in {"127.0.0.1", "localhost", "::1", "host.docker.internal"} and not (
        host.startswith("mi9-") and "." not in host
    ):
        raise HTTPException(status_code=403, detail="Host di probe non consentito")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if req.allowed_ports and port not in set(int(p) for p in req.allowed_ports):
        raise HTTPException(status_code=403, detail="Porta di probe non dichiarata")

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    try:
        with opener.open(req.url, timeout=3.0) as resp:
            return {"ok": 200 <= resp.status < 400, "status": resp.status}
    except urllib.error.HTTPError as exc:
        return {"ok": 200 <= exc.code < 400, "status": exc.code}
    except Exception as exc:
        return {"ok": False, "status": None, "error": redact_secrets(str(exc))[:200]}
