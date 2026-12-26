"""Per-workload sandbox launcher used by the isolated runner service.

Runs as a short-lived child process (no threads) that applies resource limits,
CPU affinity, Landlock filesystem/process scoping, then execs the real workload.
Kept stdlib-only so it can run before the application package is imported.
"""

from __future__ import annotations

import ctypes
import errno
import json
import os
import resource
import sys
from pathlib import Path

# Linux Landlock ABI constants (see include/uapi/linux/landlock.h)
_SYS_LANDLOCK_CREATE_RULESET = 444
_SYS_LANDLOCK_ADD_RULE = 445
_SYS_LANDLOCK_RESTRICT_SELF = 446
_LANDLOCK_CREATE_RULESET_VERSION = 1
_LANDLOCK_RULE_PATH_BENEATH = 1

_FS_EXECUTE = 1 << 0
_FS_WRITE_FILE = 1 << 1
_FS_READ_FILE = 1 << 2
_FS_READ_DIR = 1 << 3
_FS_REMOVE_DIR = 1 << 4
_FS_REMOVE_FILE = 1 << 5
_FS_MAKE_CHAR = 1 << 6
_FS_MAKE_DIR = 1 << 7
_FS_MAKE_REG = 1 << 8
_FS_MAKE_SOCK = 1 << 9
_FS_MAKE_FIFO = 1 << 10
_FS_MAKE_BLOCK = 1 << 11
_FS_MAKE_SYM = 1 << 12
_FS_REFER = 1 << 13
_FS_TRUNCATE = 1 << 14
_FS_IOCTL_DEV = 1 << 15
_ALL_FS = (1 << 16) - 1
_RO_FS = _FS_EXECUTE | _FS_READ_FILE | _FS_READ_DIR
_RW_FS = _ALL_FS
_DEV_FS = _FS_READ_FILE | _FS_WRITE_FILE | _FS_IOCTL_DEV
_FILE_RO = _FS_READ_FILE

_SCOPE_ABSTRACT_UNIX_SOCKET = 1 << 0
_SCOPE_SIGNAL = 1 << 1
_SCOPES = _SCOPE_ABSTRACT_UNIX_SOCKET | _SCOPE_SIGNAL

_PR_SET_NO_NEW_PRIVS = 38
_PR_SET_DUMPABLE = 4
_O_PATH = 0o10000000

_SYSTEM_RO_DIRS = ("/usr", "/usr/local", "/lib", "/lib64", "/bin", "/sbin", "/etc")
_DEV_RO_RW = ("/dev/null", "/dev/zero", "/dev/urandom", "/dev/random", "/dev/tty")
_PROC_RO_FILES = ("/proc/cpuinfo", "/proc/meminfo", "/proc/stat")


class _RulesetAttr(ctypes.Structure):
    _fields_ = [
        ("handled_access_fs", ctypes.c_uint64),
        ("handled_access_net", ctypes.c_uint64),
        ("scoped", ctypes.c_uint64),
    ]


class _PathBeneathAttr(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("allowed_access", ctypes.c_uint64),
        ("parent_fd", ctypes.c_int32),
    ]


def _libc() -> ctypes.CDLL:
    return ctypes.CDLL(None, use_errno=True)


def landlock_abi() -> int:
    """Return the kernel Landlock ABI version, or a negative errno when unavailable."""
    try:
        libc = _libc()
        libc.syscall.restype = ctypes.c_long
        res = libc.syscall(
            _SYS_LANDLOCK_CREATE_RULESET,
            ctypes.c_void_p(0),
            ctypes.c_size_t(0),
            ctypes.c_uint32(_LANDLOCK_CREATE_RULESET_VERSION),
        )
        return int(res)
    except Exception:
        return -int(errno.ENOSYS)


def _add_path_rule(libc: ctypes.CDLL, ruleset_fd: int, path: str, access: int) -> None:
    if not os.path.exists(path):
        return
    fd = os.open(path, _O_PATH | os.O_CLOEXEC)
    try:
        attr = _PathBeneathAttr(allowed_access=access, parent_fd=fd)
        res = libc.syscall(
            _SYS_LANDLOCK_ADD_RULE,
            ctypes.c_int(ruleset_fd),
            ctypes.c_int(_LANDLOCK_RULE_PATH_BENEATH),
            ctypes.byref(attr),
            ctypes.c_uint32(0),
        )
        if res != 0:
            raise OSError(ctypes.get_errno(), f"landlock_add_rule fallito per {path}")
    finally:
        os.close(fd)


def apply_landlock(project_root: Path, tmp_dir: Path) -> None:
    """Confine the current process and all descendants to the project, own tmp and system read-only paths."""
    abi = landlock_abi()
    if abi < 6:
        raise RuntimeError(f"Landlock ABI >= 6 richiesto per l'isolamento (trovato {abi})")
    libc = _libc()
    ruleset = _RulesetAttr(handled_access_fs=_ALL_FS, handled_access_net=0, scoped=_SCOPES)
    ruleset_fd = libc.syscall(
        _SYS_LANDLOCK_CREATE_RULESET,
        ctypes.byref(ruleset),
        ctypes.c_size_t(ctypes.sizeof(ruleset)),
        ctypes.c_uint32(0),
    )
    if ruleset_fd < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset fallito")
    try:
        for directory in _SYSTEM_RO_DIRS:
            _add_path_rule(libc, ruleset_fd, directory, _RO_FS)
        for device in _DEV_RO_RW:
            _add_path_rule(libc, ruleset_fd, device, _DEV_FS)
        for proc_file in _PROC_RO_FILES:
            _add_path_rule(libc, ruleset_fd, proc_file, _FILE_RO)
        # Only the workload's own /proc/<pid> is readable (no other workload or runner environ).
        _add_path_rule(libc, ruleset_fd, f"/proc/{os.getpid()}", _RO_FS)
        _add_path_rule(libc, ruleset_fd, str(project_root), _RW_FS)
        _add_path_rule(libc, ruleset_fd, str(tmp_dir), _RW_FS)
        if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "prctl no_new_privs fallito")
        res = libc.syscall(
            _SYS_LANDLOCK_RESTRICT_SELF, ctypes.c_int(ruleset_fd), ctypes.c_uint32(0)
        )
        if res != 0:
            raise OSError(ctypes.get_errno(), "landlock_restrict_self fallito")
    finally:
        os.close(ruleset_fd)


def apply_limits(cfg: dict) -> None:
    mem_mb = int(cfg.get("mem_mb") or 512)
    exe_name = Path(str(cfg.get("argv", ["python"])[0])).name.lower()
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (4096, 4096))
    except (ValueError, OSError):
        pass
    if not (exe_name.startswith("node") or exe_name.startswith("npm")):
        limit = mem_mb * 1024 * 1024
        try:
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ValueError, OSError):
            pass
    cores = cfg.get("cpu_cores") or []
    if cores:
        try:
            os.sched_setaffinity(0, set(int(c) for c in cores))
        except (AttributeError, OSError, ValueError):
            pass
    try:
        _libc().prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    except Exception:
        pass


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write("runner_sandbox: configurazione mancante\n")
        return 126
    try:
        cfg = json.loads(sys.argv[1])
        project_root = Path(str(cfg["project_root"])).resolve()
        tmp_dir = Path(str(cfg["tmp_dir"])).resolve()
        argv = [str(a) for a in cfg["argv"]]
        apply_limits(cfg)
        apply_landlock(project_root, tmp_dir)
    except Exception as exc:  # pragma: no cover - exercised only on broken kernels/config
        sys.stderr.write(f"runner_sandbox: {exc}\n")
        return 126
    try:
        os.execvp(argv[0], argv)
    except OSError as exc:
        sys.stderr.write(f"runner_sandbox: exec fallito: {exc}\n")
        return 127


if __name__ == "__main__":
    raise SystemExit(main())
