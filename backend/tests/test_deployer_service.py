"""Tests for the isolated Docker deployer service (validation, auth, command construction)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app import deployer_service


@pytest.fixture()
def deployer_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setenv("OPSDECK_DEPLOY_TOKEN", "deployer-test-secret-token-at-least-32-chars")
    monkeypatch.setenv("OPSDECK_DEPLOYER_PROJECTS_DIR", str(projects))
    monkeypatch.setenv("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
    client = TestClient(deployer_service.app)
    return client, projects


def _headers() -> dict[str, str]:
    return {"X-Deploy-Token": os.environ["OPSDECK_DEPLOY_TOKEN"]}


def _make_project(projects: Path, slug: str, compose: str | None = None, dockerfile: str | None = None) -> Path:
    current = projects / slug / "current"
    current.mkdir(parents=True)
    if compose is not None:
        (current / "docker-compose.yml").write_text(compose, encoding="utf-8")
    if dockerfile is not None:
        (current / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    return current


def test_deployer_requires_token(deployer_env) -> None:
    client, _ = deployer_env
    assert client.get("/health").status_code == 200
    assert client.post("/docker/deploy", json={"slug": "x"}).status_code == 401
    assert client.post("/docker/deploy", json={"slug": "x"}, headers={"X-Deploy-Token": "wrong"}).status_code == 401


def test_deployer_compose_build_and_up_with_limits(deployer_env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, projects = deployer_env
    current = _make_project(
        projects,
        "demo-web",
        compose="services:\n  web:\n    image: nginx:alpine\n    ports:\n      - '18099:80'\n    mem_limit: 100g\n",
    )
    calls: list[list[str]] = []
    overrides: list[dict] = []

    def fake_run(argv, cwd, timeout, extra_env=None):
        calls.append(list(argv))
        for idx, item in enumerate(argv):
            if item == "-f" and idx + 1 < len(argv) and ".opsdeck-security-" in str(argv[idx + 1]):
                overrides.append(yaml.safe_load(Path(argv[idx + 1]).read_text(encoding="utf-8")))
        return 0, "ok", "", False

    monkeypatch.setattr(deployer_service, "_run", fake_run)
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={
            "slug": "demo-web",
            "version": "v1",
            "mode": "compose",
            "compose_file": "docker-compose.yml",
            "ports": ["18099:80"],
            "resource_limits": {"mem_mb": 128, "cpus": 0.5},
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    assert calls[0][:6] == ["docker", "compose", "-p", "mi9-demo-web", "-f", str(current / "docker-compose.yml")]
    assert "build" in calls[0] and "--memory" in calls[0] and "128m" in calls[0]
    assert calls[1][:6] == ["docker", "compose", "-p", "mi9-demo-web", "-f", str(current / "docker-compose.yml")]
    assert "up" in calls[1] and "-d" in calls[1] and "--no-build" in calls[1]
    assert overrides, "override compose non generato"
    svc = overrides[0]["services"]["web"]
    assert svc["mem_limit"] == "128m"
    assert svc["memswap_limit"] == "128m"
    assert svc["cpus"] == 0.5
    assert svc["pids_limit"] == 256
    assert svc["deploy"]["resources"]["limits"]["memory"] == "128m"
    assert "CHOWN" not in svc["cap_drop"]
    assert not list(current.glob(".opsdeck-security-*.yml"))


def test_deployer_rejects_host_mount_external_network_and_bad_slug(deployer_env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, projects = deployer_env
    _make_project(projects, "bad-mount", compose="services:\n  web:\n    image: alpine:3.20\n    volumes:\n      - /etc:/host\n")
    _make_project(
        projects,
        "bad-net",
        compose="services:\n  web:\n    image: alpine:3.20\n    networks:\n      - shared\nnetworks:\n  shared:\n    external: true\n",
    )
    monkeypatch.setattr(deployer_service, "_run", lambda *a, **k: (0, "ok", "", False))
    for slug in ("bad-mount", "bad-net"):
        resp = client.post(
            "/docker/deploy",
            headers=_headers(),
            json={"slug": slug, "version": "v1", "mode": "compose", "resource_limits": {"mem_mb": 128, "cpus": 0.5}},
        )
        assert resp.status_code == 403, (slug, resp.text)
    assert client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "../evil", "version": "v1", "mode": "compose"},
    ).status_code == 400
    assert client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "missing", "version": "v1", "mode": "compose"},
    ).status_code == 404


def test_deployer_dockerfile_build_and_run_with_limits(deployer_env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, projects = deployer_env
    _make_project(projects, "demo-df", dockerfile="FROM alpine:3.20\nRUN echo hi\n")
    calls: list[list[str]] = []

    def fake_run(argv, cwd, timeout, extra_env=None):
        calls.append(list(argv))
        return 0, "ok", "", False

    monkeypatch.setattr(deployer_service, "_run", fake_run)
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={
            "slug": "demo-df",
            "version": "v2",
            "mode": "dockerfile",
            "container_name": "mi9-demo-df",
            "ports": ["18099:80"],
            "resource_limits": {"mem_mb": 128, "cpus": 0.5},
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    build = calls[0]
    assert build[:2] == ["docker", "build"]
    assert "--memory" in build and "128m" in build
    assert "--cpu-quota" in build and "50000" in build
    run = calls[2]
    assert run[:3] == ["docker", "run", "-d"]
    assert "--cap-drop=ALL" not in run
    assert "NET_RAW" in run and "CHOWN" not in run
    assert "--memory" in run and "128m" in run
    assert "--cpus" in run and "0.5" in run
    assert "--pids-limit=256" in run
    assert "mi9/demo-df:v2" in run


def test_deployer_rejects_privileged_dockerfile_and_bad_container(deployer_env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, projects = deployer_env
    _make_project(projects, "bad-df", dockerfile="FROM alpine:3.20\nRUN --network=host echo hi\n")
    monkeypatch.setattr(deployer_service, "_run", lambda *a, **k: (0, "ok", "", False))
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "bad-df", "version": "v1", "mode": "dockerfile", "container_name": "mi9-bad-df"},
    )
    assert resp.status_code == 403
    _make_project(projects, "good-df", dockerfile="FROM alpine:3.20\n")
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "good-df", "version": "v1", "mode": "dockerfile", "container_name": "mi9-other"},
    )
    assert resp.status_code == 403


def test_deployer_rejects_symlink_escape_and_traversal(deployer_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, projects = deployer_env
    monkeypatch.setattr(deployer_service, "_run", lambda *a, **k: (0, "ok", "", False))
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "docker-compose.yml").write_text("services:\n  web:\n    image: alpine:3.20\n", encoding="utf-8")
    (outside / "Dockerfile").write_text("FROM alpine:3.20\n", encoding="utf-8")
    link_proj = projects / "link-proj"
    link_proj.mkdir()
    (link_proj / "current").symlink_to(outside, target_is_directory=True)
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "link-proj", "version": "v1", "mode": "compose"},
    )
    assert resp.status_code in {403, 404}

    current = _make_project(projects, "file-link")
    (current / "docker-compose.yml").unlink(missing_ok=True)
    (current / "docker-compose.yml").symlink_to(outside / "docker-compose.yml")
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "file-link", "version": "v1", "mode": "compose"},
    )
    assert resp.status_code == 403

    current2 = _make_project(projects, "df-link")
    (current2 / "Dockerfile").unlink(missing_ok=True)
    (current2 / "Dockerfile").symlink_to(outside / "Dockerfile")
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "df-link", "version": "v1", "mode": "dockerfile"},
    )
    assert resp.status_code == 403

    for slug, version in [("demo;id", "v1"), ("demo", "v1;id"), ("../etc", "v1")]:
        resp = client.post(
            "/docker/deploy",
            headers=_headers(),
            json={"slug": slug, "version": version, "mode": "compose"},
        )
        assert resp.status_code == 400, (slug, version, resp.text)
    _make_project(projects, "port-check", dockerfile="FROM alpine:3.20\n")
    resp = client.post(
        "/docker/deploy",
        headers=_headers(),
        json={"slug": "port-check", "version": "v1", "mode": "dockerfile", "ports": ["18080:80;id"]},
    )
    assert resp.status_code in {400, 403}
    assert client.post("/docker/down", headers=_headers(), json={"slug": "file-link"}).status_code in {403, 404}


def test_deployer_token_required_for_down(deployer_env) -> None:
    client, _ = deployer_env
    assert client.post("/docker/down", json={"slug": "demo"}).status_code == 401
    assert client.post("/docker/down", json={"slug": "demo"}, headers={"X-Deploy-Token": "wrong"}).status_code == 401


def test_deployer_down_commands(deployer_env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, projects = deployer_env
    _make_project(projects, "down-web", compose="services:\n  web:\n    image: alpine:3.20\n")
    calls: list[list[str]] = []

    def fake_run(argv, cwd, timeout, extra_env=None):
        calls.append(list(argv))
        return 0, "ok", "", False

    monkeypatch.setattr(deployer_service, "_run", fake_run)
    resp = client.post(
        "/docker/down",
        headers=_headers(),
        json={"slug": "down-web", "mode": "compose", "compose_file": "docker-compose.yml"},
    )
    assert resp.status_code == 200, resp.text
    assert calls[0][:6] == ["docker", "compose", "-p", "mi9-down-web", "-f", str(projects / "down-web" / "current" / "docker-compose.yml")]
    assert "down" in calls[0] and "--remove-orphans" in calls[0]
