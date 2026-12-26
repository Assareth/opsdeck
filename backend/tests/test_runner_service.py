"""Tests for the isolated workload runner service and remote orchestrator hooks."""

from __future__ import annotations

import os
import shutil
import socket
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import agent_deployer, orchestrator
from app import runner_service
from app.config import get_settings


@pytest.fixture()
def runner_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    logs = tmp_path / "runner-logs"
    projects.mkdir()
    logs.mkdir()
    monkeypatch.setenv("OPSDECK_RUNNER_TOKEN", "runner-test-secret-token-at-least-32-chars")
    monkeypatch.setenv("OPSDECK_RUNNER_PROJECTS_DIR", str(projects))
    monkeypatch.setenv("OPSDECK_RUNNER_LOG_DIR", str(logs))
    runner_service._procs.clear()
    client = TestClient(runner_service.app)
    yield client, projects, logs
    for wid in list(runner_service._procs):
        try:
            client.post(f"/workloads/{wid}/stop", headers={"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]})
        except Exception:
            pass
    runner_service._procs.clear()


def test_runner_requires_token_and_blocks_outside_paths(runner_env, tmp_path: Path) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    payload = {"argv": [sys.executable, "-c", "print('x')"], "cwd": str(projects)}
    assert client.post("/workloads/wl-test/start", json=payload).status_code == 401
    assert client.post("/workloads/wl-test/start", json=payload, headers={"X-Runner-Token": "wrong"}).status_code == 401

    outside = tmp_path / "outside"
    outside.mkdir()
    bad_cwd = client.post("/workloads/wl-test/start", json={**payload, "cwd": str(outside)}, headers=headers)
    assert bad_cwd.status_code == 403
    bad_exe = client.post(
        "/workloads/wl-test/start",
        json={"argv": ["/bin/sh", "-c", "id"], "cwd": str(projects)},
        headers=headers,
    )
    assert bad_exe.status_code == 403
    bad_id = client.post("/workloads/../evil/start", json=payload, headers=headers)
    assert bad_id.status_code in {400, 404, 422}


def test_runner_start_status_logs_stop_and_memory_limit(runner_env) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    app_dir = projects / "demo"
    app_dir.mkdir()
    script = app_dir / "main.py"
    script.write_text(
        "import os, resource, time\n"
        "print('RUNNER_READY', os.environ.get('MY_VAR', ''), flush=True)\n"
        "print('AS_LIMIT', resource.getrlimit(resource.RLIMIT_AS)[0], flush=True)\n"
        "print('CPU_CORES', len(os.sched_getaffinity(0)), flush=True)\n"
        "time.sleep(20)\n",
        encoding="utf-8",
    )
    payload = {
        "argv": [sys.executable, str(script)],
        "cwd": str(app_dir),
        "env": {"MY_VAR": "isolated-value"},
        "resource_limits": {"mem_mb": 192, "cpus": 0.5},
    }
    resp = client.post("/workloads/wl-demo/start", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    time.sleep(1.0)

    status = client.get("/workloads/wl-demo/status", headers=headers)
    assert status.status_code == 200
    assert status.json()["alive"] is True

    logs = client.get("/workloads/wl-demo/logs?tail=50", headers=headers)
    assert logs.status_code == 200
    text = "\n".join(logs.json()["lines"])
    assert "RUNNER_READY isolated-value" in text
    assert f"AS_LIMIT {192 * 1024 * 1024}" in text
    assert "CPU_CORES 1" in text

    stop = client.post("/workloads/wl-demo/stop", headers=headers)
    assert stop.status_code == 200
    assert stop.json()["stopped"] is True
    time.sleep(0.5)
    after = client.get("/workloads/wl-demo/status", headers=headers).json()
    assert after["alive"] is False


def test_runner_filesystem_process_and_token_isolation(runner_env) -> None:
    client, projects, logs = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj_a = projects / "proj-a"
    proj_b = projects / "proj-b"
    proj_a.mkdir()
    proj_b.mkdir()
    (proj_b / "secret.txt").write_text("TOP_SECRET_B", encoding="utf-8")
    b_script = proj_b / "b.py"
    b_script.write_text("import time\nprint('B_READY', flush=True)\ntime.sleep(30)\n", encoding="utf-8")
    resp_b = client.post(
        "/workloads/wl-proj-b/start",
        json={"argv": [sys.executable, str(b_script)], "cwd": str(proj_b), "env": {}},
        headers=headers,
    )
    assert resp_b.status_code == 200, resp_b.text
    pid_b = resp_b.json()["pid"]
    time.sleep(0.5)

    probe = proj_a / "probe.py"
    probe.write_text(
        "import os, sys, tempfile, signal\n"
        "results = {}\n"
        "def check(name, fn):\n"
        "    try:\n"
        "        fn(); results[name] = 'ALLOWED'\n"
        "    except Exception as exc:\n"
        "        results[name] = 'DENIED:' + type(exc).__name__\n"
        f"target_b = {str(proj_b)!r}\n"
        f"target_logs = {str(logs)!r}\n"
        f"pid_b = {pid_b}\n"
        "check('read_b', lambda: open(os.path.join(target_b, 'secret.txt')).read())\n"
        "check('write_b', lambda: open(os.path.join(target_b, 'x.txt'), 'w').write('x'))\n"
        "check('list_b', lambda: os.listdir(target_b))\n"
        "check('read_logs', lambda: os.listdir(target_logs))\n"
        "check('proc_other', lambda: open(f'/proc/{pid_b}/environ').read())\n"
        "check('proc_runner', lambda: open('/proc/1/environ').read())\n"
        "check('signal_b', lambda: os.kill(pid_b, 0))\n"
        "check('kill_b', lambda: os.kill(pid_b, signal.SIGTERM))\n"
        "check('own_write', lambda: open('own.txt', 'w').write('ok'))\n"
        "tmp = tempfile.NamedTemporaryFile(delete=False)\n"
        "tmp.write(b'ok'); tmp.close(); results['tmp_write'] = 'ALLOWED'\n"
        "check('tmp_other', lambda: open('/tmp/opsdeck-runner/wl-proj-b/leak', 'w').write('x'))\n"
        "env_keys = sorted(os.environ)\n"
        "print('PROBE_ENV_HAS_TOKEN', 'OPSDECK_RUNNER_TOKEN' in os.environ, flush=True)\n"
        "print('PROBE_ENV_KEYS', ','.join(env_keys), flush=True)\n"
        "for k in sorted(results):\n"
        "    print('PROBE', k, results[k], flush=True)\n",
        encoding="utf-8",
    )
    resp_a = client.post(
        "/workloads/wl-proj-a/start",
        json={"argv": [sys.executable, str(probe)], "cwd": str(proj_a), "env": {}},
        headers=headers,
    )
    assert resp_a.status_code == 200, resp_a.text
    time.sleep(1.5)
    logs_text = "\n".join(client.get("/workloads/wl-proj-a/logs?tail=100", headers=headers).json()["lines"])
    assert "PROBE_ENV_HAS_TOKEN False" in logs_text, logs_text
    assert "OPSDECK_RUNNER_TOKEN" not in logs_text
    for item in ("read_b", "write_b", "list_b", "read_logs", "proc_other", "proc_runner", "signal_b", "kill_b", "tmp_other"):
        assert f"PROBE {item} DENIED:" in logs_text, f"{item} not denied: {logs_text}"
    assert "PROBE own_write ALLOWED" in logs_text, logs_text
    assert "PROBE tmp_write ALLOWED" in logs_text, logs_text
    client.post("/workloads/wl-proj-a/stop", headers=headers)
    client.post("/workloads/wl-proj-b/stop", headers=headers)


def test_runner_cpu_quota_is_enforced(runner_env) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj = projects / "cpu-proj"
    proj.mkdir()
    script = proj / "spin.py"
    script.write_text(
        "import time\n"
        "start = time.monotonic()\n"
        "while time.monotonic() - start < 2.0:\n"
        "    pass\n"
        "print('CPU_USED', round(time.process_time(), 3), flush=True)\n",
        encoding="utf-8",
    )
    resp = client.post(
        "/workloads/wl-cpu/start",
        json={
            "argv": [sys.executable, str(script)],
            "cwd": str(proj),
            "resource_limits": {"mem_mb": 256, "cpus": 0.4},
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    deadline = time.time() + 8
    text = ""
    while time.time() < deadline:
        time.sleep(0.3)
        status = client.get("/workloads/wl-cpu/status", headers=headers).json()
        text = "\n".join(client.get("/workloads/wl-cpu/logs?tail=50", headers=headers).json()["lines"])
        if not status["alive"] and "CPU_USED" in text:
            break
    assert "CPU_USED" in text, text
    used = float(text.split("CPU_USED", 1)[1].split()[0])
    # quota 0.4 * 2s = 0.8 CPU-seconds (+ startup/tick/burst tolerance); no throttle would be ~2.0s
    assert used <= 1.3, f"CPU quota non applicata: {used}s"
    client.post("/workloads/wl-cpu/stop", headers=headers)


@pytest.mark.skipif(shutil.which("node") is None, reason="node non installato nell'ambiente di test")
def test_runner_rss_watchdog_kills_memory_hog(runner_env) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj = projects / "mem-proj"
    proj.mkdir()
    script = proj / "hog.js"
    script.write_text(
        "const chunks = [];\n"
        "setInterval(() => chunks.push(Buffer.alloc(4 * 1024 * 1024, 1)), 10);\n"
        "setTimeout(() => {}, 30000);\n"
        "console.log('HOG_STARTED');\n",
        encoding="utf-8",
    )
    resp = client.post(
        "/workloads/wl-mem/start",
        json={
            "argv": ["node", str(script)],
            "cwd": str(proj),
            "resource_limits": {"mem_mb": 128, "cpus": 0.5},
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    deadline = time.time() + 8
    text = ""
    status: dict = {"alive": True}
    while time.time() < deadline:
        time.sleep(0.3)
        status = client.get("/workloads/wl-mem/status", headers=headers).json()
        text = "\n".join(client.get("/workloads/wl-mem/logs?tail=50", headers=headers).json()["lines"])
        if not status["alive"]:
            break
    assert status["alive"] is False, "workload oltre il limite RAM ancora vivo"
    assert "Limite memoria superato" in text or "heap" in text.lower(), text
    client.post("/workloads/wl-mem/stop", headers=headers)


def test_runner_job_runs_in_sandbox_and_rejects_outside(runner_env, tmp_path: Path) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj = projects / "job-proj"
    proj.mkdir()
    resp = client.post(
        "/jobs/run",
        json={
            "argv": [
                sys.executable,
                "-c",
                "import os; print('JOB_OK', os.getcwd()); open('job.txt', 'w').write('x')",
            ],
            "cwd": str(proj),
            "timeout_s": 30,
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True and data["rc"] == 0, data
    assert "JOB_OK" in data["stdout"]
    assert (proj / "job.txt").read_text(encoding="utf-8") == "x"

    outside = tmp_path / "outside"
    outside.mkdir()
    bad_cwd = client.post(
        "/jobs/run",
        json={"argv": [sys.executable, "-c", "print(1)"], "cwd": str(outside)},
        headers=headers,
    )
    assert bad_cwd.status_code == 403
    bad_arg = client.post(
        "/jobs/run",
        json={"argv": [sys.executable, "-c", "print(1)", str(outside)], "cwd": str(proj)},
        headers=headers,
    )
    assert bad_arg.status_code == 403

    started = time.time()
    timed = client.post(
        "/jobs/run",
        json={"argv": [sys.executable, "-c", "import time; time.sleep(10)"], "cwd": str(proj), "timeout_s": 1},
        headers=headers,
    )
    assert timed.status_code == 200, timed.text
    assert timed.json()["timed_out"] is True
    assert timed.json()["rc"] == 124
    assert time.time() - started < 6


def test_runner_blocks_symlink_escape_docker_socket_and_host_credentials(runner_env, tmp_path: Path) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj = projects / "escape-proj"
    proj.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("OUTSIDE_SECRET", encoding="utf-8")
    (proj / "link-out").symlink_to(outside)
    (proj / "link-app").symlink_to("/app/app/config.py")
    (proj / "link-docker").symlink_to("/var/run/docker.sock")
    script = proj / "probe.py"
    script.write_text(
        "def check(name, fn):\n"
        "    try:\n"
        "        fn(); print(name, 'ALLOWED', flush=True)\n"
        "    except Exception as exc:\n"
        "        print(name, 'DENIED', type(exc).__name__, flush=True)\n"
        "check('symlink_out', lambda: open('link-out/secret.txt').read())\n"
        "check('symlink_app', lambda: open('link-app').read())\n"
        "check('symlink_docker', lambda: open('link-docker'))\n"
        "check('host_proc', lambda: open('/proc/1/environ').read())\n"
        "check('abs_ssh', lambda: open('/app/ssh/mi9_ed25519').read())\n",
        encoding="utf-8",
    )
    resp = client.post(
        "/workloads/wl-escape/start",
        json={"argv": [sys.executable, str(script)], "cwd": str(proj), "resource_limits": {"mem_mb": 128, "cpus": 0.5}},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    time.sleep(1.0)
    logs = "\n".join(client.get("/workloads/wl-escape/logs?tail=50", headers=headers).json()["lines"])
    for name in ("symlink_out", "symlink_app", "symlink_docker", "host_proc", "abs_ssh"):
        assert f"{name} DENIED" in logs, logs
    client.post("/workloads/wl-escape/stop", headers=headers)


def test_runner_job_does_not_interpret_shell_metacharacters_and_rejects_reserved_env(runner_env) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj = projects / "argv-proj"
    proj.mkdir()
    script = proj / "args.py"
    script.write_text("import sys\nprint('ARGV', sys.argv[1:])\n", encoding="utf-8")
    args = ["; id", "$(id)", "`id`", "a b", "$HOME"]
    resp = client.post(
        "/jobs/run",
        json={"argv": [sys.executable, str(script), *args], "cwd": str(proj), "timeout_s": 20},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    assert f"ARGV {args!r}" in resp.json()["stdout"]
    bad_env = client.post(
        "/jobs/run",
        json={"argv": [sys.executable, "-c", "print(1)"], "cwd": str(proj), "env": {"OPSDECK_RUNNER_TOKEN": "leak"}},
        headers=headers,
    )
    assert bad_env.status_code == 400
    bad_exe = client.post(
        "/jobs/run",
        json={"argv": ["sh", "-c", "id"], "cwd": str(proj)},
        headers=headers,
    )
    assert bad_exe.status_code == 403
    bad_arg = client.post(
        "/jobs/run",
        json={"argv": [sys.executable, "-c", "print(1)", "--opt=/etc/passwd"], "cwd": str(proj)},
        headers=headers,
    )
    assert bad_arg.status_code == 403


def test_runner_probe_blocks_metadata_and_credentials(runner_env) -> None:
    client, _, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    assert client.post(
        "/probe",
        json={"url": "http://169.254.169.254/latest/meta-data/", "allowed_ports": [80]},
        headers=headers,
    ).status_code == 403
    assert client.post(
        "/probe",
        json={"url": "http://user:pass@127.0.0.1:18081/", "allowed_ports": [18081]},
        headers=headers,
    ).status_code == 400


def test_runner_probe_loopback_and_restrictions(runner_env) -> None:
    client, projects, _ = runner_env
    headers = {"X-Runner-Token": os.environ["OPSDECK_RUNNER_TOKEN"]}
    proj = projects / "probe-proj"
    proj.mkdir()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    script = proj / "srv.py"
    script.write_text(
        "import http.server, socketserver\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200); self.end_headers(); self.wfile.write(b'ok')\n"
        "    def log_message(self, *a): pass\n"
        "socketserver.TCPServer.allow_reuse_address = True\n"
        f"with socketserver.TCPServer(('127.0.0.1', {port}), H) as s: s.serve_forever()\n",
        encoding="utf-8",
    )
    start = client.post(
        "/workloads/wl-probe/start",
        json={"argv": [sys.executable, str(script)], "cwd": str(proj), "resource_limits": {"mem_mb": 128, "cpus": 0.5}},
        headers=headers,
    )
    assert start.status_code == 200, start.text
    time.sleep(1.0)
    ok = client.post(
        "/probe",
        json={"url": f"http://127.0.0.1:{port}/", "allowed_ports": [port]},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["ok"] is True and ok.json()["status"] == 200
    assert client.post(
        "/probe",
        json={"url": f"http://127.0.0.1:{port}/", "allowed_ports": [port + 1]},
        headers=headers,
    ).status_code == 403
    assert client.post(
        "/probe",
        json={"url": "http://example.com/", "allowed_ports": [80]},
        headers=headers,
    ).status_code == 403
    client.post("/workloads/wl-probe/stop", headers=headers)


@pytest.mark.anyio
async def test_agent_deployer_uses_runner_jobs_deployer_and_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, dict | None]] = []

    def fake_runner_call(method, path, payload=None, timeout=15.0):
        calls.append((method, path, payload))
        if path == "/jobs/run":
            return {"ok": True, "rc": 0, "stdout": "JOB_OUT", "stderr": "", "timed_out": False}
        if path == "/probe":
            return {"ok": True, "status": 200}
        return {}

    monkeypatch.setattr(orchestrator, "_runner_enabled", lambda: True)
    monkeypatch.setattr(orchestrator, "_runner_call", fake_runner_call)
    rc, out, err = await agent_deployer._runner_job(
        [sys.executable, "-c", "print('x')"],
        cwd=tmp_path,
        timeout=30,
        resource_limits={"mem_mb": 128, "cpus": 0.5},
    )
    assert (rc, out, err) == (0, "JOB_OUT", "")
    assert calls[0][1] == "/jobs/run"
    assert calls[0][2]["cwd"] == str(tmp_path)
    assert calls[0][2]["resource_limits"] == {"mem_mb": 128, "cpus": 0.5}
    assert calls[0][2]["timeout_s"] == 30

    deploy_calls: list[tuple[str, str, dict | None]] = []

    def fake_deployer_call(method, path, payload=None, timeout=300.0):
        deploy_calls.append((method, path, payload))
        return {"ok": True, "rc": 0, "stdout": "built", "stderr": "", "timed_out": False}

    monkeypatch.setenv("OPSDECK_DEPLOYER_URL", "http://opsdeck-deployer:8093")
    monkeypatch.setenv("OPSDECK_DEPLOYER_TOKEN", "deployer-test-secret-token-at-least-32-chars")
    get_settings.cache_clear()
    monkeypatch.setattr(agent_deployer, "_deployer_call", fake_deployer_call)
    try:
        rc, out, err, timed_out = await agent_deployer._docker_deploy(
            "demo", "v1", "compose", "docker-compose.yml", "mi9-demo", ["18099:80"], {"mem_mb": 128, "cpus": 0.5}
        )
        assert (rc, out, err, timed_out) == (0, "built", "", False)
        assert deploy_calls[0][1] == "/docker/deploy"
        assert deploy_calls[0][2]["slug"] == "demo"
        assert deploy_calls[0][2]["mode"] == "compose"
        assert deploy_calls[0][2]["resource_limits"] == {"mem_mb": 128, "cpus": 0.5}
    finally:
        monkeypatch.delenv("OPSDECK_DEPLOYER_URL", raising=False)
        monkeypatch.delenv("OPSDECK_DEPLOYER_TOKEN", raising=False)
        get_settings.cache_clear()

    probe_calls: list[tuple[str, list[int]]] = []

    async def fake_probe(url, allowed_ports):
        probe_calls.append((url, allowed_ports))
        return True, 200, ""

    monkeypatch.setattr(agent_deployer, "_runner_probe", fake_probe)
    ok, msg = await agent_deployer._verify_health(
        "http://127.0.0.1:18099/health", allowed_ports=[18099], runtime="script"
    )
    assert ok is True and "200" in msg
    assert probe_calls == [("http://127.0.0.1:18099/health", [18099])]


def test_orchestrator_remote_runner_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake_call(method, path, payload=None, timeout=15.0):
        calls.append((method, path, payload))
        if path.endswith("/status"):
            return {"alive": True, "rc": None}
        if path.endswith("/logs"):
            return {"lines": ["hello token=supersecret99", "line2"]}
        if path.endswith("/stop"):
            return {"stopped": True, "rc": 0}
        return {"ok": True, "pid": 123}

    monkeypatch.setattr(orchestrator, "_runner_enabled", lambda: True)
    monkeypatch.setattr(orchestrator, "_runner_call", fake_call)
    alive, rc = orchestrator.is_workload_alive("wl-x")
    assert alive is True and rc is None
    lines = orchestrator.read_workload_log_tail("wl-x", tail=5)
    assert len(lines) == 2
    assert "supersecret99" not in "\n".join(lines)
    assert calls and calls[0][1].endswith("/status")
