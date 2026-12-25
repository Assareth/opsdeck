"""Tests for unified service auto-discovery, oneshot/timer states, security validation, and Gocker."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services import discovery_service, gocker_service, processes_service, system_monitor
from tests.conftest import login_with_csrf


def test_categorize_rules():
    assert discovery_service._categorize("gocker.service", "PaaS", "systemd_user") == "infrastruttura"
    assert discovery_service._categorize("opencode-server.service", "AI", "systemd_user") == "ai"
    assert discovery_service._categorize("aiostreams", "ghcr.io/viren070/aiostreams", "docker") == "streaming"
    assert discovery_service._categorize("phase7-shadow.service", "lab", "systemd_user") == "bot_automazioni"
    assert discovery_service._categorize("warehouse-sniper", "/srv/sniper", "project") == "bot_automazioni"
    assert discovery_service._categorize("mi9-dashboard", "OpsDeck", "docker") == "monitoraggio"
    assert discovery_service._categorize("coolify-db", "postgres:15-alpine", "docker") == "database"
    assert discovery_service._categorize("homeserver-backup.timer", "", "timer") == "pianificate"


def test_classify_systemd_oneshot_and_batch():
    ok_oneshot = discovery_service._classify_systemd_unit(
        {"active": "inactive", "sub": "dead", "type": "oneshot", "result": "success", "exit_status": 0, "exited_at": "Fri 2026-12-25"},
        {"unit": "homeserver-backup.timer", "active": "active"},
    )
    assert ok_oneshot[0] == "healthy"
    assert ok_oneshot[1] == "Completato (OK)"

    err_oneshot = discovery_service._classify_systemd_unit(
        {"active": "failed", "sub": "failed", "type": "oneshot", "result": "exit-code", "exit_status": 1, "exited_at": "Fri 2026-12-25"},
        {"unit": "homeserver-backup.timer", "active": "active"},
    )
    assert err_oneshot[0] == "error"

    done_batch = discovery_service._classify_systemd_unit(
        {"active": "inactive", "sub": "dead", "type": "simple", "result": "success", "exit_status": 0, "exited_at": "Fri 2026-12-25"},
        None,
    )
    assert done_batch[0] == "inactive"
    assert done_batch[1] == "Completato"


def test_standalone_bot_detection():
    assert discovery_service._is_standalone_script_or_bot(
        {"user": "ersi", "comm": "python3", "args": "/usr/bin/python3 /home/ersi/bots/my_bot.py"}
    )
    assert not discovery_service._is_standalone_script_or_bot(
        {"user": "root", "comm": "sshd-session", "args": "sshd-session: ersi@pts/0"}
    )


def test_security_id_validation():
    with pytest.raises(ValueError):
        discovery_service._validate_service_id("systemd_user:bad;id")
    with pytest.raises(ValueError):
        discovery_service._validate_service_id("docker:../etc/passwd")
    assert discovery_service._validate_service_id("docker:aiostreams") == ("docker", "aiostreams")


@pytest.mark.anyio
async def test_gocker_app_id_validation():
    with pytest.raises(ValueError):
        await gocker_service.gocker_app_action("../../me", "start")


def test_system_snapshot_has_swap():
    snap = system_monitor.get_system_snapshot(force=True)
    assert "swap_used_gb" in snap["memory"]
    assert "swap_total_gb" in snap["memory"]
    assert "swap_percent" in snap["memory"]


def test_critical_unit_stop_blocked():
    with pytest.raises(PermissionError):
        processes_service._check_unit_control_allowed("docker.service", "stop")
    with pytest.raises(PermissionError):
        processes_service._check_unit_control_allowed("tailscaled.service", "stop")


def test_discovery_and_gocker_endpoints():
    with TestClient(app) as tc:
        login_with_csrf(tc)
        resp = tc.get("/api/services/inventory")
        assert resp.status_code == 200
        data = resp.json()
        assert "services" in data
        assert "summary" in data
        states = {s["state"] for s in data["services"]}
        assert {"healthy", "experiment", "inactive"}.issubset(states)

        g_resp = tc.get("/api/gocker/overview")
        assert g_resp.status_code == 200
        g_data = g_resp.json()
        assert g_data["connected"] is True
        assert g_data["version"] == "v0.3.5"
