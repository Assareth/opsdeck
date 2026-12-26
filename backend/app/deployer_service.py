"""Isolated Docker deployment executor.

Runs as an unprivileged, read-only-rootfs container with no Docker socket mount.
It talks to the Docker API through the dedicated deploy frontend of the socket
proxy (reachable only on the deploy_proxy_net internal network) and validates
every compose file / Dockerfile again before invoking the Docker CLI.

The dashboard never receives Docker control access: it calls this service over
an authenticated internal HTTP API on a separate internal network.
"""

from __future__ import annotations

import hmac
import os
import re
import signal
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from app.services import compose_guard

app = FastAPI(title="OpsDeck Isolated Deployer", docs_url=None, redoc_url=None, openapi_url=None)

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_CONTAINER_RE = re.compile(r"^mi9-[a-z0-9][a-z0-9_-]{0,62}$")
_MAX_OUTPUT_BYTES = 65536
_DEPLOY_LOCK = threading.Lock()


def _projects_root() -> Path:
    root = Path(os.environ.get("OPSDECK_DEPLOYER_PROJECTS_DIR", "/srv/projects")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _expected_token() -> str:
    return os.environ.get("OPSDECK_DEPLOY_TOKEN", "").strip()


def require_deploy_token(x_deploy_token: str = Header(default="", alias="X-Deploy-Token")) -> None:
    expected = _expected_token()
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="Deployer token non configurato")
    if not hmac.compare_digest(x_deploy_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Deployer token non valido")


def _docker_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    cfg_dir = Path(os.environ.get("DOCKER_CONFIG", "/tmp/docker-config"))
    cfg_dir.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
        "DOCKER_HOST": os.environ.get("DOCKER_HOST", "tcp://docker-socket-proxy:2375"),
        "DOCKER_CONFIG": str(cfg_dir),
        "DOCKER_CLI_HINTS": "false",
        "BUILDKIT_PROGRESS": "plain",
        "COMPOSE_PROGRESS": "plain",
        "COMPOSE_PARALLEL_LIMIT": "1",
    }
    if extra:
        env.update(extra)
    return env


def _tail(file_obj: Any, max_bytes: int = _MAX_OUTPUT_BYTES) -> str:
    try:
        file_obj.seek(0, os.SEEK_END)
        size = file_obj.tell()
        file_obj.seek(max(0, size - max_bytes))
        return file_obj.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _run(argv: list[str], cwd: Path, timeout: int, extra_env: dict[str, str] | None = None) -> tuple[int, str, str, bool]:
    """Run a Docker CLI command with bounded output and process-group timeout."""
    with tempfile.TemporaryFile() as out_fh, tempfile.TemporaryFile() as err_fh:
        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(cwd),
                env=_docker_env(extra_env),
                stdin=subprocess.DEVNULL,
                stdout=out_fh,
                stderr=err_fh,
                start_new_session=True,
            )
        except OSError as exc:
            return 127, "", f"Avvio comando fallito: {exc}", False
        timed_out = False
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except OSError:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    proc.kill()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            rc = 124
        return rc, _tail(out_fh), _tail(err_fh), timed_out


def _validate_slug(slug: str) -> str:
    clean = (slug or "").strip().lower()
    if not _SLUG_RE.match(clean):
        raise ValueError("Slug progetto non valido")
    return clean


def _validate_version(version: str) -> str:
    clean = (version or "").strip()
    if not clean:
        clean = "latest"
    if not _VERSION_RE.match(clean):
        raise ValueError("Versione non valida")
    return clean


def _project_paths(slug: str) -> tuple[Path, Path]:
    root = _projects_root()
    project_root = (root / slug).resolve()
    if not project_root.is_relative_to(root) or project_root == root:
        raise PermissionError("Percorso progetto non valido")
    current_dir = (project_root / "current").resolve()
    if not current_dir.is_relative_to(project_root) or not current_dir.is_dir():
        raise FileNotFoundError("Directory current del progetto non trovata")
    return project_root, current_dir


def _safe_child(current_dir: Path, name: str, label: str) -> Path:
    clean = (name or "").strip()
    if not clean or "/" in clean or "\\" in clean or clean in {".", ".."}:
        raise PermissionError(f"{label} non valido")
    candidate = (current_dir / clean).resolve()
    if not candidate.is_relative_to(current_dir):
        raise PermissionError(f"{label} fuori dalla directory current")
    return candidate


def _limits(raw: dict[str, Any] | None) -> tuple[int, float]:
    raw = raw or {}
    try:
        mem_mb = int(raw.get("mem_mb") or 512)
    except (TypeError, ValueError):
        mem_mb = 512
    try:
        cpus = float(raw.get("cpus") or 0.75)
    except (TypeError, ValueError):
        cpus = 0.75
    return max(32, min(4096, mem_mb)), max(0.1, min(4.0, cpus))


class DeployRequest(BaseModel):
    slug: str
    version: str = "v1"
    mode: Literal["compose", "dockerfile"] = "compose"
    compose_file: str = "docker-compose.yml"
    container_name: str = ""
    ports: list[str] = []
    resource_limits: dict[str, Any] = {}
    env_file: str = ".env"
    timeout_s: int = 240


class DownRequest(BaseModel):
    slug: str
    mode: Literal["compose", "dockerfile"] = "compose"
    compose_file: str = "docker-compose.yml"
    container_name: str = ""


def _compose_path(current_dir: Path, name: str) -> Path:
    if name not in {"docker-compose.yml", "compose.yml"}:
        raise PermissionError("File compose non consentito")
    path = _safe_child(current_dir, name, "File compose")
    if not path.is_file():
        raise FileNotFoundError(f"File compose non trovato: {name}")
    return path


def _deploy_compose(req: DeployRequest, project_root: Path, current_dir: Path, mem_mb: int, cpus: float) -> dict[str, Any]:
    compose_path = _compose_path(current_dir, req.compose_file)
    compose_guard.validate_compose_file(compose_path, project_root)
    override_path = compose_guard.write_compose_security_override(
        compose_path, current_dir, mem_mb=mem_mb, cpus=cpus, pids_limit=256, slug=req.slug
    )
    project_name = f"mi9-{req.slug}"
    try:
        # Build with the legacy builder so --memory is enforced; BuildKit ignores it.
        build_argv = [
            "docker", "compose", "-p", project_name,
            "-f", str(compose_path), "-f", str(override_path),
            "build", "--memory", f"{mem_mb}m",
        ]
        rc, out, err, timed_out = _run(
            build_argv, current_dir, min(req.timeout_s, 300),
            {"DOCKER_BUILDKIT": "0", "COMPOSE_PARALLEL_LIMIT": "1"},
        )
        if rc != 0:
            return {"ok": False, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out, "phase": "build"}
        up_argv = [
            "docker", "compose", "-p", project_name,
            "-f", str(compose_path), "-f", str(override_path),
            "up", "-d", "--no-build", "--pull", "missing",
        ]
        rc, out, err, timed_out = _run(up_argv, current_dir, min(req.timeout_s, 300))
        return {"ok": rc == 0, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out, "phase": "up"}
    finally:
        override_path.unlink(missing_ok=True)


def _deploy_dockerfile(req: DeployRequest, project_root: Path, current_dir: Path, mem_mb: int, cpus: float) -> dict[str, Any]:
    dockerfile = _safe_child(current_dir, "Dockerfile", "Dockerfile")
    compose_guard.validate_dockerfile(dockerfile, project_root)
    container_name = req.container_name or f"mi9-{req.slug}"
    if not _CONTAINER_RE.match(container_name) or container_name != f"mi9-{req.slug}":
        raise PermissionError("Nome container non consentito")
    ports = compose_guard.validate_ports(req.ports)
    image = f"mi9/{req.slug}:{req.version}"
    quota = max(10000, int(cpus * 100000))
    build_argv = [
        "docker", "build",
        "--memory", f"{mem_mb}m", "--memory-swap", f"{mem_mb}m",
        "--cpu-period", "100000", "--cpu-quota", str(quota),
        "--ulimit", "nofile=1024:1024",
        "-t", image, ".",
    ]
    rc, out, err, timed_out = _run(
        build_argv, current_dir, min(req.timeout_s, 300),
        {"DOCKER_BUILDKIT": "0"},
    )
    if rc != 0:
        return {"ok": False, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out, "phase": "build"}
    _run(["docker", "rm", "-f", container_name], current_dir, 30)
    run_argv = [
        "docker", "run", "-d",
        "--name", container_name,
        "--restart", "unless-stopped",
        "--security-opt=no-new-privileges:true",
        "--pids-limit=256",
        "--memory", f"{mem_mb}m",
        "--memory-swap", f"{mem_mb}m",
        "--cpus", str(cpus),
        "--log-opt", "max-size=10m",
        "--log-opt", "max-file=3",
        "--label", "mi9.managed=true",
        "--label", f"mi9.slug={req.slug}",
    ]
    for cap in compose_guard.CAP_DROP_BASELINE:
        run_argv.extend(["--cap-drop", cap])
    env_path = _safe_child(current_dir, req.env_file or ".env", "File env")
    if env_path.is_file():
        run_argv.extend(["--env-file", str(env_path)])
    for port in ports:
        run_argv.extend(["-p", port])
    run_argv.append(image)
    rc, out, err, timed_out = _run(run_argv, current_dir, 60)
    return {"ok": rc == 0, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out, "phase": "run"}


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "opsdeck-deployer"}


@app.post("/docker/deploy", dependencies=[Depends(require_deploy_token)])
def deploy(req: DeployRequest) -> dict[str, Any]:
    try:
        slug = _validate_slug(req.slug)
        req.slug = slug
        req.version = _validate_version(req.version)
        project_root, current_dir = _project_paths(slug)
        mem_mb, cpus = _limits(req.resource_limits)
        with _DEPLOY_LOCK:
            if req.mode == "compose":
                return _deploy_compose(req, project_root, current_dir, mem_mb, cpus)
            return _deploy_dockerfile(req, project_root, current_dir, mem_mb, cpus)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/docker/down", dependencies=[Depends(require_deploy_token)])
def down(req: DownRequest) -> dict[str, Any]:
    try:
        slug = _validate_slug(req.slug)
        project_root, current_dir = _project_paths(slug)
        with _DEPLOY_LOCK:
            if req.mode == "compose":
                compose_path = _compose_path(current_dir, req.compose_file)
                compose_guard.validate_compose_file(compose_path, project_root)
                rc, out, err, timed_out = _run(
                    ["docker", "compose", "-p", f"mi9-{slug}", "-f", str(compose_path), "down", "--remove-orphans"],
                    current_dir, 120,
                )
                return {"ok": rc == 0, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out}
            container_name = req.container_name or f"mi9-{slug}"
            if not _CONTAINER_RE.match(container_name) or container_name != f"mi9-{slug}":
                raise PermissionError("Nome container non consentito")
            rc, out, err, timed_out = _run(["docker", "rm", "-f", container_name], current_dir, 30)
            return {"ok": rc == 0, "rc": rc, "stdout": out, "stderr": err, "timed_out": timed_out}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
