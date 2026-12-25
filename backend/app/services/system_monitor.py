"""Hardware telemetry monitor for homeserver (Ubuntu Server live & dev demo)."""

from __future__ import annotations

import math
import platform
import random
import threading
import time
from pathlib import Path
from typing import Any

import psutil

from app.config import get_settings
from app.db import utc_now_iso
from app.store import store

_net_lock = threading.Lock()
_prev_net: tuple[float, int, int] | None = None
_demo_start = time.monotonic()

MI9_SPEC_ROWS = [
    {"component": "Modello", "spec": "Mini PC"},
    {"component": "Processore", "spec": "AMD Ryzen 3 4300U"},
    {"component": "Core / Thread", "spec": "4 core / 4 thread"},
    {"component": "RAM", "spec": "16 GB (14.1 GiB utilizzabili)"},
    {"component": "SSD", "spec": "468 GB"},
    {"component": "GPU integrata", "spec": "AMD Radeon Graphics"},
    {"component": "Sistema operativo", "spec": "Ubuntu Server 26.04.1 LTS"},
]


def is_demo_mode() -> bool:
    settings = get_settings()
    if settings.demo_mode == "true":
        return True
    if settings.demo_mode == "false":
        return False
    return platform.system().lower() != "linux"


def _read_int_file(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _read_linux_cpu_model() -> str:
    for cpuinfo in (Path("/host/proc/cpuinfo"), Path("/proc/cpuinfo")):
        if cpuinfo.exists():
            try:
                for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.lower().startswith("model name"):
                        _, val = line.split(":", 1)
                        if val.strip():
                            return val.strip()
            except OSError:
                pass
    return platform.processor() or "x86_64 CPU"


def _read_host_hostname() -> str:
    host_hn = Path("/host/etc/hostname")
    if host_hn.exists():
        try:
            val = host_hn.read_text(encoding="utf-8", errors="ignore").strip()
            if val:
                return val
        except OSError:
            pass
    return platform.node()


def _read_host_os_pretty() -> str:
    for rel in (Path("/host/etc/os-release"), Path("/etc/os-release")):
        if rel.exists():
            try:
                for line in rel.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
            except OSError:
                pass
    return f"{platform.system()} {platform.release()}"


def _read_host_uptime_seconds() -> int:
    host_up = Path("/host/proc/uptime")
    if host_up.exists():
        try:
            first = host_up.read_text(encoding="utf-8").split()[0]
            return max(0, int(float(first)))
        except (OSError, ValueError, IndexError):
            pass
    return max(0, int(time.time() - psutil.boot_time()))


def _read_host_memory_and_swap() -> dict[str, float]:
    """Prefer /host/proc/meminfo when mounted so host RAM & swap are exact."""
    meminfo = Path("/host/proc/meminfo")
    if meminfo.exists():
        try:
            vals: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ":" not in line:
                    continue
                k, rest = line.split(":", 1)
                parts = rest.strip().split()
                if parts:
                    vals[k] = int(parts[0])  # kB
            if "MemTotal" in vals and "MemAvailable" in vals:
                total_kb = vals["MemTotal"]
                avail_kb = vals["MemAvailable"]
                used_kb = max(0, total_kb - avail_kb)
                swap_total_kb = vals.get("SwapTotal", 0)
                swap_free_kb = vals.get("SwapFree", 0)
                swap_used_kb = max(0, swap_total_kb - swap_free_kb)
                return {
                    "used_gb": round(used_kb / (1024 * 1024), 2),
                    "total_gb": round(total_kb / (1024 * 1024), 2),
                    "available_gb": round(avail_kb / (1024 * 1024), 2),
                    "percent": round((used_kb / max(1, total_kb)) * 100.0, 1),
                    "swap_used_gb": round(swap_used_kb / (1024 * 1024), 2),
                    "swap_total_gb": round(swap_total_kb / (1024 * 1024), 2),
                    "swap_percent": round((swap_used_kb / max(1, swap_total_kb)) * 100.0, 1) if swap_total_kb > 0 else 0.0,
                }
        except (OSError, ValueError):
            pass

    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return {
        "used_gb": round(mem.used / (1024**3), 2),
        "total_gb": round(mem.total / (1024**3), 2),
        "available_gb": round(mem.available / (1024**3), 2),
        "percent": round(mem.percent, 1),
        "swap_used_gb": round(swap.used / (1024**3), 2),
        "swap_total_gb": round(swap.total / (1024**3), 2),
        "swap_percent": round(swap.percent, 1),
    }


def _read_amd_igpu_sysfs() -> dict[str, Any]:
    """Read AMD iGPU sysfs metrics when running on Linux."""
    drm_root = Path("/sys/class/drm")
    if drm_root.exists():
        for card_dir in sorted(drm_root.glob("card*/device")):
            busy = _read_int_file(card_dir / "gpu_busy_percent")
            vram_used = _read_int_file(card_dir / "mem_info_vram_used") or 0
            vram_total = _read_int_file(card_dir / "mem_info_vram_total") or 0
            temp_c: float | None = None
            for hwmon_temp in card_dir.glob("hwmon/hwmon*/temp1_input"):
                raw = _read_int_file(hwmon_temp)
                if raw is not None:
                    temp_c = round(raw / 1000.0, 1)
                    break
            if busy is not None or temp_c is not None or vram_total > 0:
                return {
                    "load_percent": float(busy or 0.0),
                    "vram_used_mb": round(vram_used / (1024 * 1024)),
                    "vram_total_mb": round(vram_total / (1024 * 1024)),
                    "temp_c": temp_c,
                }

    # Fallback: scan /sys/class/hwmon for amdgpu
    hwmon_root = Path("/sys/class/hwmon")
    if hwmon_root.exists():
        for hw in sorted(hwmon_root.glob("hwmon*")):
            try:
                name = (hw / "name").read_text(encoding="utf-8").strip().lower()
                if name == "amdgpu":
                    raw = _read_int_file(hw / "temp1_input")
                    if raw is not None:
                        return {"load_percent": 0.0, "vram_used_mb": 0, "vram_total_mb": 0, "temp_c": round(raw / 1000.0, 1)}
            except OSError:
                continue
    return {"load_percent": 0.0, "vram_used_mb": 0, "vram_total_mb": 0, "temp_c": None}


def _read_linux_cpu_temp() -> float | None:
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, NotImplementedError, OSError):
        temps = {}
    if temps:
        for preferred in ("k10temp", "zenpower", "coretemp", "acpitz"):
            entries = temps.get(preferred)
            if entries:
                return round(entries[0].current, 1)
        for entries in temps.values():
            if entries:
                return round(entries[0].current, 1)

    hwmon_root = Path("/sys/class/hwmon")
    if hwmon_root.exists():
        for preferred in ("k10temp", "zenpower", "coretemp", "acpitz"):
            for hw in sorted(hwmon_root.glob("hwmon*")):
                try:
                    name = (hw / "name").read_text(encoding="utf-8").strip().lower()
                    if name == preferred:
                        raw = _read_int_file(hw / "temp1_input")
                        if raw is not None:
                            return round(raw / 1000.0, 1)
                except OSError:
                    continue
    return None


def _read_host_net_bytes() -> tuple[int, int]:
    """Read aggregate physical + tailscale host network bytes from /host/proc/net/dev."""
    net_dev = Path("/host/proc/1/net/dev")
    if not net_dev.exists():
        net_dev = Path("/host/proc/net/dev")
    if net_dev.exists():
        try:
            rx_total = 0
            tx_total = 0
            for line in net_dev.read_text(encoding="utf-8", errors="ignore").splitlines()[2:]:
                if ":" not in line:
                    continue
                iface, rest = line.split(":", 1)
                iface = iface.strip()
                if iface == "lo" or iface.startswith(("veth", "br-", "docker")):
                    continue
                cols = rest.split()
                if len(cols) >= 9:
                    rx_total += int(cols[0])
                    tx_total += int(cols[8])
            if rx_total > 0 or tx_total > 0:
                return rx_total, tx_total
        except (OSError, ValueError):
            pass
    counters = psutil.net_io_counters()
    return counters.bytes_recv, counters.bytes_sent


def _compute_net_rates() -> tuple[float, float, float, float]:
    """Return (rx_kbps, tx_kbps, total_rx_gb, total_tx_gb)."""
    global _prev_net
    bytes_recv, bytes_sent = _read_host_net_bytes()
    now = time.monotonic()
    with _net_lock:
        if _prev_net is None:
            _prev_net = (now, bytes_recv, bytes_sent)
            rx_kbps, tx_kbps = 0.0, 0.0
        else:
            prev_t, prev_rx, prev_tx = _prev_net
            dt = max(now - prev_t, 0.2)
            rx_kbps = round(max(0, bytes_recv - prev_rx) / dt / 1024.0, 1)
            tx_kbps = round(max(0, bytes_sent - prev_tx) / dt / 1024.0, 1)
            _prev_net = (now, bytes_recv, bytes_sent)
    return (
        rx_kbps,
        tx_kbps,
        round(bytes_recv / (1024**3), 2),
        round(bytes_sent / (1024**3), 2),
    )


def _demo_snapshot() -> dict[str, Any]:
    t = time.monotonic() - _demo_start
    wave = math.sin(t * 0.45)
    wave2 = math.cos(t * 0.28)
    cpu_base = 18.0 + 6.5 * wave + random.uniform(-1.2, 1.2)
    per_thread = [
        round(max(2.0, min(95.0, cpu_base + 8.0 * math.sin(t * 0.7 + idx * 0.9) + random.uniform(-1.5, 1.5))), 1)
        for idx in range(12)
    ]
    cpu_total = round(sum(per_thread) / len(per_thread), 1)
    cpu_freq_ghz = round(2.7 + 0.4 * max(0.0, wave) + random.uniform(-0.04, 0.05), 2)
    cpu_temp = round(36.5 + 3.2 * wave + random.uniform(-0.4, 0.5), 1)
    cpu_power_w = round(8.5 + (cpu_total / 100.0) * 14.0 + random.uniform(-0.4, 0.4), 1)

    ram_total_gb = 16.0
    ram_used_gb = round(3.1 + 0.2 * wave2 + random.uniform(-0.05, 0.05), 2)
    ram_percent = round((ram_used_gb / ram_total_gb) * 100.0, 1)

    ssd_total_gb = 468.0
    ssd_used_gb = 22.0
    ssd_percent = round((ssd_used_gb / ssd_total_gb) * 100.0, 1)

    gpu_load = round(max(2.0, 12.0 + 6.0 * wave2 + random.uniform(-1.0, 1.0)), 1)
    gpu_vram_total_mb = 512
    gpu_vram_used_mb = round(160 + 20 * wave2)
    gpu_temp = round(31.0 + 2.2 * wave2, 1)

    net_rx = round(max(12.0, 85.0 + 38.0 * math.sin(t * 0.6) + random.uniform(-6.0, 6.0)), 1)
    net_tx = round(max(8.0, 42.0 + 18.0 * math.cos(t * 0.5) + random.uniform(-4.0, 4.0)), 1)
    uptime_seconds = 2 * 86400 + 4 * 3600 + int(t)

    return {
        "timestamp": utc_now_iso(),
        "mode": "demo",
        "server_name": get_settings().server_name,
        "os": "Ubuntu 26.04.1 LTS (Preview)",
        "kernel": "7.0.0-30-generic",
        "uptime_seconds": uptime_seconds,
        "cpu": {
            "model": "AMD Ryzen 5 7640HS",
            "arch": "Zen 2 (7 nm)",
            "cores": 6,
            "threads": 12,
            "usage_percent": cpu_total,
            "per_thread": per_thread,
            "freq_ghz": cpu_freq_ghz,
            "base_ghz": 2.7,
            "boost_ghz": 3.7,
            "temp_c": cpu_temp,
            "power_w": cpu_power_w,
            "tdp_range": "10–25 W",
            "load_avg": [round(cpu_total / 25.0, 2), round(cpu_total / 27.0, 2), round(cpu_total / 30.0, 2)],
        },
        "memory": {
            "used_gb": ram_used_gb,
            "total_gb": ram_total_gb,
            "available_gb": round(ram_total_gb - ram_used_gb, 2),
            "percent": ram_percent,
            "swap_used_gb": 0.19,
            "swap_total_gb": 11.04,
            "swap_percent": 1.7,
        },
        "storage": {
            "mount": "/",
            "used_gb": ssd_used_gb,
            "total_gb": ssd_total_gb,
            "free_gb": round(ssd_total_gb - ssd_used_gb, 2),
            "percent": ssd_percent,
            "warning": ssd_percent >= 75.0,
        },
        "igpu": {
            "model": "AMD Radeon Graphics",
            "arch": "Vega · 5 CU",
            "max_ghz": 1.4,
            "load_percent": gpu_load,
            "vram_used_mb": gpu_vram_used_mb,
            "vram_total_mb": gpu_vram_total_mb,
            "temp_c": gpu_temp,
        },
        "network": {
            "rx_kbps": net_rx,
            "tx_kbps": net_tx,
            "total_rx_gb": 18.24,
            "total_tx_gb": 7.87,
        },
    }


def _live_snapshot() -> dict[str, Any]:
    per_thread = [round(v, 1) for v in psutil.cpu_percent(interval=None, percpu=True)]
    cpu_total = round(sum(per_thread) / len(per_thread), 1) if per_thread else round(psutil.cpu_percent(), 1)
    freq = psutil.cpu_freq()
    freq_ghz = round(freq.current / 1000.0, 2) if freq and freq.current else 0.0
    mem_info = _read_host_memory_and_swap()
    disk = psutil.disk_usage("/")
    rx_kbps, tx_kbps, total_rx_gb, total_tx_gb = _compute_net_rates()
    igpu = _read_amd_igpu_sysfs()
    load1, load5, load15 = psutil.getloadavg() if hasattr(psutil, "getloadavg") else (0.0, 0.0, 0.0)
    ssd_percent = round(disk.percent, 1)
    cpu_model = _read_linux_cpu_model()
    cores_phys = psutil.cpu_count(logical=False) or psutil.cpu_count(logical=True) or len(per_thread)
    threads_log = psutil.cpu_count(logical=True) or len(per_thread)

    return {
        "timestamp": utc_now_iso(),
        "mode": "live",
        "server_name": get_settings().server_name,
        "os": _read_host_os_pretty(),
        "kernel": platform.release(),
        "uptime_seconds": _read_host_uptime_seconds(),
        "cpu": {
            "model": cpu_model,
            "arch": platform.machine() or "x86_64",
            "cores": cores_phys,
            "threads": threads_log,
            "usage_percent": cpu_total,
            "per_thread": per_thread,
            "freq_ghz": freq_ghz,
            "base_ghz": round((freq.min / 1000.0), 2) if freq and freq.min else 0.0,
            "boost_ghz": round((freq.max / 1000.0), 2) if freq and freq.max else 0.0,
            "temp_c": _read_linux_cpu_temp(),
            "power_w": 0.0,
            "tdp_range": "Host CPU",
            "load_avg": [round(load1, 2), round(load5, 2), round(load15, 2)],
        },
        "memory": mem_info,
        "storage": {
            "mount": "/",
            "used_gb": round(disk.used / (1024**3), 2),
            "total_gb": round(disk.total / (1024**3), 2),
            "free_gb": round(disk.free / (1024**3), 2),
            "percent": ssd_percent,
            "warning": ssd_percent >= 75.0,
        },
        "igpu": {
            "model": "AMD Radeon Graphics" if "amd" in cpu_model.lower() else (
                "GPU Integrata" if (igpu["vram_total_mb"] or igpu["load_percent"] or Path("/dev/dri/renderD128").exists()) else "GPU N/D"
            ),
            "arch": platform.machine() or "x86_64",
            "max_ghz": 0.0,
            "load_percent": igpu["load_percent"],
            "vram_used_mb": igpu["vram_used_mb"],
            "vram_total_mb": igpu["vram_total_mb"],
            "temp_c": igpu["temp_c"],
        },
        "network": {
            "rx_kbps": rx_kbps,
            "tx_kbps": tx_kbps,
            "total_rx_gb": total_rx_gb,
            "total_tx_gb": total_tx_gb,
        },
    }


_snap_lock = threading.Lock()
_cached_snapshot: dict[str, Any] | None = None
_cached_at: float = 0.0
_last_db_push: float = 0.0
_collector_stop = threading.Event()
_collector_thread: threading.Thread | None = None


def _collect_and_maybe_persist(force: bool = False, persist_interval_s: float = 20.0) -> dict[str, Any]:
    global _cached_snapshot, _cached_at, _last_db_push
    now = time.monotonic()
    with _snap_lock:
        if not force and _cached_snapshot is not None and (now - _cached_at) < 2.0:
            return dict(_cached_snapshot)
    snap = _demo_snapshot() if is_demo_mode() else _live_snapshot()
    should_push = False
    with _snap_lock:
        _cached_snapshot = snap
        _cached_at = now
        if force or (now - _last_db_push) >= persist_interval_s:
            _last_db_push = now
            should_push = True
    if should_push:
        history_point = {
            "time": snap["timestamp"][11:19],
            "cpu": snap["cpu"]["usage_percent"],
            "ram": snap["memory"]["percent"],
            "igpu": snap["igpu"]["load_percent"],
            "net_rx": snap["network"]["rx_kbps"],
            "net_tx": snap["network"]["tx_kbps"],
            "temp": snap["cpu"]["temp_c"] or 0.0,
        }
        try:
            store.push_telemetry(history_point)
        except Exception:
            pass
    return dict(snap)


def _collector_loop() -> None:
    while not _collector_stop.wait(5.0):
        try:
            _collect_and_maybe_persist(force=True, persist_interval_s=20.0)
        except Exception:
            pass


def start_telemetry_collector() -> None:
    global _collector_thread
    with _snap_lock:
        if _collector_thread is not None and _collector_thread.is_alive():
            return
        _collector_stop.clear()
        _collector_thread = threading.Thread(
            target=_collector_loop, name="mi9-telemetry", daemon=True
        )
        _collector_thread.start()


def stop_telemetry_collector() -> None:
    global _collector_thread, _cached_snapshot, _cached_at, _last_db_push
    _collector_stop.set()
    t = _collector_thread
    if t is not None and t.is_alive():
        t.join(timeout=2.0)
    with _snap_lock:
        _collector_thread = None
        _cached_snapshot = None
        _cached_at = 0.0
        _last_db_push = 0.0


def get_system_snapshot(force: bool = False) -> dict[str, Any]:
    return _collect_and_maybe_persist(force=force, persist_interval_s=20.0)


def get_telemetry_history() -> list[dict[str, Any]]:
    history = store.get_telemetry_history()
    if not history:
        _collect_and_maybe_persist(force=True, persist_interval_s=0.0)
        history = store.get_telemetry_history()
    return history


def get_hardware_specs() -> dict[str, Any]:
    if is_demo_mode():
        specs = MI9_SPEC_ROWS
    else:
        snap = get_system_snapshot()
        specs = [
            {"component": "Hostname", "spec": _read_host_hostname() or snap["server_name"]},
            {"component": "Nome Nodo", "spec": snap["server_name"]},
            {"component": "Sistema Operativo", "spec": snap["os"]},
            {"component": "Kernel", "spec": snap["kernel"]},
            {"component": "Processore", "spec": snap["cpu"]["model"]},
            {"component": "Core / Thread", "spec": f"{snap['cpu']['cores']} core / {snap['cpu']['threads']} thread"},
            {"component": "Frequenza CPU", "spec": f"{snap['cpu']['freq_ghz']} GHz" if snap["cpu"]["freq_ghz"] else "N/D"},
            {"component": "RAM Totale", "spec": f"{snap['memory']['total_gb']} GB"},
            {"component": "Swap", "spec": f"{snap['memory'].get('swap_used_gb', 0)} / {snap['memory'].get('swap_total_gb', 0)} GB"},
            {"component": "Storage (/)", "spec": f"{snap['storage']['used_gb']} / {snap['storage']['total_gb']} GB ({snap['storage']['free_gb']} GB liberi)"},
            {"component": "GPU", "spec": snap["igpu"]["model"]},
        ]
    return {
        "specs": specs,
        "intended_uses": [
            "Home server operativo 24/7",
            "Gocker deploy & container orchestration",
            "OpenCode AI & Orchestration Manager",
            "Streaming stack (AIOStreams, Jackett, Torrentio)",
            "Automazioni, bot e sperimentazione Python",
            "Monitoraggio & backup automatici",
        ],
        "checklist": store.list_checklist(),
    }


def update_checklist_item(item_id: str, verified: bool, notes: str) -> dict[str, Any] | None:
    return store.update_checklist(item_id, verified, notes)
