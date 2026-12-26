"""Shared, dependency-light validation for project compose files and Dockerfiles.

Used by both the dashboard (pre-flight validation) and the isolated deployer
service (defense in depth before invoking the Docker CLI).  It intentionally
depends only on the standard library and PyYAML so it can run in the minimal
deployer process without database/config imports.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any

import yaml

# Host ports reserved for OpsDeck and the host services it manages.
RESERVED_HOST_PORTS = {22, 8000, 8088, 8089, 11434, 5432, 6379, 4096, 4097, 4098, 8765, 8766}
PORT_MAP_RE = re.compile(r"^(?:127\.0\.0\.1:)?(\d{2,5})(?::(\d{2,5}))?(?:/(?:tcp|udp))?$")

# Baseline capability drop for project containers: removes raw sockets, device
# creation, capability changes, audit writes, file-capability changes and chroot
# while keeping the standard capabilities ordinary images need to start
# (CHOWN, SETUID/SETGID, DAC_OVERRIDE, FOWNER, FSETID, KILL, NET_BIND_SERVICE).
CAP_DROP_BASELINE = ["NET_RAW", "MKNOD", "SETPCAP", "AUDIT_WRITE", "SETFCAP", "SYS_CHROOT"]

_DANGEROUS_DOCKERFILE_RUN = re.compile(
    r"^\s*RUN\b.*--(?:network\s*=\s*host|security\s*=\s*insecure|allow\s*=)",
    re.IGNORECASE,
)
_DANGEROUS_DOCKERFILE_MOUNT = re.compile(
    r"^\s*RUN\b.*--mount\s*=\s*[^\n]*type=bind[^\n]*source\s*=\s*/",
    re.IGNORECASE,
)


def reject_interpolation(value: Any, label: str) -> None:
    text = str(value or "")
    if "$" in text:
        raise PermissionError(f"{label}: interpolazione/variabili compose non consentite ('{text[:80]}')")


def resolve_compose_host_path(raw_path: str, compose_dir: Path, project_root: Path, label: str) -> Path:
    """Resolve a compose host path relative to the compose directory and require it inside project_root."""
    clean = str(raw_path or "").strip()
    if not clean:
        raise PermissionError(f"{label}: percorso vuoto non consentito")
    reject_interpolation(clean, label)
    if clean.startswith("~"):
        raise PermissionError(f"{label}: percorsi home (~) non consentiti")
    if "://" in clean:
        raise PermissionError(f"{label}: URL/contesti remoti non consentiti")
    candidate = Path(clean)
    resolved = (candidate if candidate.is_absolute() else compose_dir / candidate).resolve()
    root_resolved = project_root.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise PermissionError(f"{label} fuori dal progetto bloccato: {raw_path}")
    return resolved


def validate_compose_port_mapping(raw_port: Any, svc_name: str) -> None:
    if isinstance(raw_port, int):
        return  # container-only port, no host publish
    if isinstance(raw_port, dict):
        published = raw_port.get("published")
        if published in (None, ""):
            return
        reject_interpolation(published, f"Servizio compose '{svc_name}' porta")
        host_port_raw = str(published)
    else:
        s = str(raw_port).strip().split("/", 1)[0]
        reject_interpolation(s, f"Servizio compose '{svc_name}' porta")
        if not s or ":" not in s:
            return  # container-only short syntax
        parts = s.split(":")
        if len(parts) == 2:
            host_port_raw = parts[0]
        elif len(parts) == 3:
            host_port_raw = parts[1]
        else:
            raise ValueError(f"Servizio compose '{svc_name}': mapping porta non valido '{raw_port}'")
    if "-" in host_port_raw or not host_port_raw.isdigit():
        raise ValueError(f"Servizio compose '{svc_name}': porta host non valida '{raw_port}'")
    host_port = int(host_port_raw)
    if host_port < 1024 or host_port in RESERVED_HOST_PORTS:
        raise PermissionError(f"Servizio compose '{svc_name}': porta host non consentita/riservata {host_port}")


def validate_compose_volume(entry: Any, compose_dir: Path, project_root: Path, svc_name: str) -> None:
    if isinstance(entry, dict):
        vtype = str(entry.get("type") or "").strip().lower()
        source = entry.get("source")
        if vtype in {"tmpfs"}:
            return
        if vtype == "volume":
            if source:
                reject_interpolation(source, f"Servizio compose '{svc_name}' volume")
                if str(source).startswith(("/", ".", "~")) or "/" in str(source):
                    raise PermissionError(f"Servizio compose '{svc_name}': volume non valido '{source}'")
            return
        if vtype in {"bind", ""}:
            if not source:
                raise PermissionError(f"Servizio compose '{svc_name}': bind mount senza source")
            resolve_compose_host_path(str(source), compose_dir, project_root, f"Servizio compose '{svc_name}' bind mount")
            return
        raise PermissionError(f"Servizio compose '{svc_name}': tipo volume non consentito '{vtype}'")

    v_str = str(entry)
    reject_interpolation(v_str, f"Servizio compose '{svc_name}' volume")
    source = v_str.split(":", 1)[0].strip()
    if not source:
        return
    is_bind = source.startswith(("/", ".", "~")) or "/" in source or source in {".."}
    if is_bind:
        resolve_compose_host_path(source, compose_dir, project_root, f"Servizio compose '{svc_name}' bind mount")


def validate_compose_common_path(entry: Any, compose_dir: Path, project_root: Path, label: str) -> None:
    if isinstance(entry, dict):
        raw = entry.get("file") or entry.get("path") or entry.get("source")
        if raw:
            resolve_compose_host_path(str(raw), compose_dir, project_root, label)
        return
    if isinstance(entry, list):
        for item in entry:
            validate_compose_common_path(item, compose_dir, project_root, label)
        return
    # Short env_file syntax is a path; secrets/configs short syntax is a resource name (top-level validated)
    if isinstance(entry, str):
        reject_interpolation(entry, label)
        if "/" in entry or entry.startswith(".") or entry.startswith("~"):
            resolve_compose_host_path(entry, compose_dir, project_root, label)


def validate_compose_file(compose_path: Path, project_root: Path) -> None:
    """Reject privileged flags, host namespaces, host bind-mounts/build contexts/env files outside project root, and reserved ports."""
    compose_dir = compose_path.parent.resolve()
    project_root = project_root.resolve()
    raw = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("docker-compose.yml non valido")
    if raw.get("include"):
        raise PermissionError("Direttiva compose 'include' non consentita")
    services = raw.get("services") or {}
    if not isinstance(services, dict) or not services:
        raise ValueError("docker-compose.yml privo di servizi")

    # Top-level named volumes must not use host-bind driver options or external volumes.
    top_volumes = raw.get("volumes") or {}
    if isinstance(top_volumes, dict):
        for vol_name, vol_cfg in top_volumes.items():
            if isinstance(vol_cfg, dict):
                if vol_cfg.get("driver_opts") or vol_cfg.get("device"):
                    raise PermissionError(f"Volume compose '{vol_name}' con driver_opts/device non consentito")
                if vol_cfg.get("external") or vol_cfg.get("name"):
                    raise PermissionError(f"Volume compose '{vol_name}' esterno/nominato non consentito")
                drv = str(vol_cfg.get("driver") or "").strip().lower()
                if drv and drv != "local":
                    raise PermissionError(f"Volume compose '{vol_name}' con driver non consentito: {drv}")

    # Top-level networks must be project-local bridge networks; never join host/external networks.
    top_networks = raw.get("networks") or {}
    if isinstance(top_networks, dict):
        for net_name, net_cfg in top_networks.items():
            if isinstance(net_cfg, dict):
                if net_cfg.get("external") or net_cfg.get("name"):
                    raise PermissionError(f"Rete compose '{net_name}' esterna/nominata non consentita")
                drv = str(net_cfg.get("driver") or "").strip().lower()
                if drv and drv != "bridge":
                    raise PermissionError(f"Rete compose '{net_name}' con driver non consentito: {drv}")
                if net_cfg.get("driver_opts"):
                    raise PermissionError(f"Rete compose '{net_name}' con driver_opts non consentito")

    for section in ("secrets", "configs"):
        items = raw.get(section) or {}
        if isinstance(items, dict):
            for name, cfg in items.items():
                if isinstance(cfg, dict):
                    if cfg.get("external"):
                        raise PermissionError(f"Compose {section}/{name} esterno non consentito")
                    if cfg.get("file"):
                        resolve_compose_host_path(str(cfg["file"]), compose_dir, project_root, f"Compose {section}/{name} file")

    forbidden_keys = {
        "privileged",
        "cap_add",
        "devices",
        "userns_mode",
        "volumes_from",
        "extends",
        "sysctls",
        "device_cgroup_rules",
        "cgroup_parent",
        "external_links",
    }
    for svc_name, svc in services.items():
        if not isinstance(svc, dict):
            continue
        if any(svc.get(k) for k in forbidden_keys):
            raise PermissionError(f"Servizio compose '{svc_name}' usa direttive privilegiate non consentite")
        for ns_key in ("network_mode", "pid", "ipc", "uts", "cgroup"):
            raw_val = str(svc.get(ns_key, "") or "").strip().lower()
            reject_interpolation(raw_val, f"Servizio compose '{svc_name}' {ns_key}")
            if raw_val and (
                raw_val in {"host", "service:host"}
                or raw_val.startswith("container:")
                or (ns_key == "network_mode" and raw_val not in {"bridge", "none"})
            ):
                raise PermissionError(f"Servizio compose '{svc_name}' richiede {ns_key} non consentito: {raw_val}")
        for opt in svc.get("security_opt") or []:
            if str(opt).strip().lower() not in {"no-new-privileges:true", "no-new-privileges"}:
                raise PermissionError(f"Servizio compose '{svc_name}': security_opt non consentita '{opt}'")
        for vol in svc.get("volumes") or []:
            validate_compose_volume(vol, compose_dir, project_root, svc_name)
        for key in ("env_file", "secrets", "configs"):
            entries = svc.get(key)
            if entries is None:
                continue
            if not isinstance(entries, list):
                entries = [entries]
            for entry in entries:
                validate_compose_common_path(entry, compose_dir, project_root, f"Servizio compose '{svc_name}' {key}")
        build = svc.get("build")
        if build is not None:
            if isinstance(build, str):
                resolve_compose_host_path(build, compose_dir, project_root, f"Servizio compose '{svc_name}' build context")
            elif isinstance(build, dict):
                context = str(build.get("context") or ".")
                resolve_compose_host_path(context, compose_dir, project_root, f"Servizio compose '{svc_name}' build context")
                dockerfile = build.get("dockerfile")
                if dockerfile:
                    resolve_compose_host_path(str(dockerfile), compose_dir, project_root, f"Servizio compose '{svc_name}' dockerfile")
                if (
                    build.get("additional_contexts")
                    or build.get("ssh")
                    or build.get("secrets")
                    or build.get("dockerfile_inline")
                    or build.get("entitlements")
                    or build.get("privileged")
                ):
                    raise PermissionError(f"Servizio compose '{svc_name}': build con context/ssh/secrets/dockerfile_inline/entitlements non consentito")
                build_network = str(build.get("network") or "").strip().lower()
                if build_network and build_network not in {"none", "bridge", "default"}:
                    raise PermissionError(f"Servizio compose '{svc_name}': build network non consentito: {build_network}")
            else:
                raise ValueError(f"Servizio compose '{svc_name}': sezione build non valida")
        for port in svc.get("ports") or []:
            validate_compose_port_mapping(port, svc_name)


def write_compose_security_override(
    compose_path: Path,
    current_dir: Path,
    mem_mb: int = 512,
    cpus: float = 0.75,
    pids_limit: int = 256,
    slug: str = "",
) -> Path:
    """Generate a compose override enforcing non-privileged defaults and resource caps for every service."""
    raw = yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}
    services = raw.get("services") if isinstance(raw, dict) else {}
    if not isinstance(services, dict) or not services:
        raise ValueError("docker-compose.yml privo di servizi")
    mem_mb = max(32, min(4096, int(mem_mb)))
    cpus = max(0.1, min(4.0, float(cpus)))
    pids_limit = max(16, min(1024, int(pids_limit)))
    override: dict[str, Any] = {"services": {}}
    for svc_name, svc in services.items():
        if not isinstance(svc, dict):
            continue
        entry: dict[str, Any] = {
            "cap_drop": list(CAP_DROP_BASELINE),
            "security_opt": ["no-new-privileges:true"],
            "mem_limit": f"{mem_mb}m",
            "memswap_limit": f"{mem_mb}m",
            "cpus": cpus,
            "pids_limit": pids_limit,
            "deploy": {
                "resources": {
                    "limits": {
                        "memory": f"{mem_mb}m",
                        "cpus": str(cpus),
                        "pids": pids_limit,
                    }
                }
            },
            "logging": {
                "driver": "json-file",
                "options": {"max-size": "10m", "max-file": "3"},
            },
        }
        if slug:
            entry["labels"] = {"mi9.managed": "true", "mi9.slug": slug}
        override["services"][svc_name] = entry
    fd, tmp_name = tempfile.mkstemp(prefix=".opsdeck-security-", suffix=".yml", dir=str(current_dir))
    os.close(fd)
    override_path = Path(tmp_name)
    override_path.write_text(yaml.safe_dump(override, sort_keys=False), encoding="utf-8")
    return override_path


def validate_dockerfile(dockerfile_path: Path, project_root: Path) -> None:
    """Reject Dockerfile constructs that escape the build sandbox or request host privileges."""
    resolved = dockerfile_path.resolve()
    if not resolved.is_relative_to(project_root.resolve()):
        raise PermissionError("Dockerfile fuori dal progetto")
    if not resolved.is_file():
        raise FileNotFoundError("Dockerfile non trovato")
    text = resolved.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        if _DANGEROUS_DOCKERFILE_RUN.match(line) or _DANGEROUS_DOCKERFILE_MOUNT.match(line):
            raise PermissionError(f"Dockerfile: istruzione RUN privilegiata non consentita: {line.strip()[:120]}")


def validate_ports(ports: list[Any]) -> list[str]:
    clean: list[str] = []
    for raw in ports:
        s = str(raw).strip()
        if not s:
            continue
        m = PORT_MAP_RE.match(s)
        if not m:
            raise ValueError(f"Mapping porta non valido: {s}")
        host_port = int(m.group(1))
        if host_port < 1024 or host_port in RESERVED_HOST_PORTS:
            raise PermissionError(f"Porta host non consentita/riservata: {host_port}")
        clean.append(s)
    return clean


def parse_port_numbers(ports: list[str]) -> list[int]:
    out: list[int] = []
    for raw in ports:
        s = str(raw).strip()
        if not s:
            continue
        try:
            parts = s.split(":")
            if len(parts) == 3:
                out.append(int(parts[1]))
            elif len(parts) == 2:
                out.append(int(parts[0]))
            else:
                out.append(int(parts[0]))
        except ValueError:
            continue
    return out
