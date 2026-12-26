# OpsDeck — Self-Hosted Linux Control Panel & AI Agent Deploy Hub

A centralized self-hosted control panel for managing any **24/7 home server, Mini PC, or Linux/Ubuntu VPS** from a single secure interface, with unified service auto-discovery, **Gocker PaaS** integration, and native support for external AI coding agents via **MCP**, **CLI**, and **REST API**.

![OpsDeck Overview Dashboard](docs/screenshots/overview.png)

> Customize the displayed node name in `.env` via `SERVER_NAME` (internal CLI/MCP compatibility prefixes `mi9_*` and `mi9ctl` are kept intact for backwards compatibility).

## Overview

**OpsDeck** unifies server monitoring, service discovery, application deployment, SSH access, file management, and backups into one lightweight, hardened web panel:

1. **Unified Server Administration**: live telemetry for CPU, RAM, swap, storage, GPU, and network over WebSockets; automatic discovery of Docker containers, `systemd` user/system units, timers, cron jobs, standalone scripts/bots, and Tailscale Serve routes; **Gocker PaaS** panel integration; multi-tab interactive SSH terminal; jailed file manager; WAL-safe SQLite/archive backups with SHA-256 verification; and alerts with optional Telegram notifications.
2. **Operational Hub for External AI Coding Agents (MCP + CLI + REST API)**: connect agents via the dedicated MCP server (`mcp_server/mi9_mcp_server.py`) and scoped, revocable tokens for resource profiling, archive uploads, encrypted `.env` management, versioned deployments with healthchecks, and automatic rollback.

---

## Key Features
- **Centro Servizi (Unified Auto-Discovery & 5-State Health)**:
  - Automatically discovers Docker containers, `systemd` user/system units, timers, cron jobs, standalone host processes (filtering containerized processes via `/proc/<pid>/cgroup`), and Tailscale Serve routes.
  - Classifies every item into 5 clear states: **healthy** (green), **experiment** (blue), **degraded** (yellow), **error** (red), and **inactive** (gray), distinguishing completed `oneshot` units from failures.
  - Active HTTP health probes, live log drawer (`docker logs` / `journalctl`), and Step-Up protected start/stop/restart actions.
- **Deploy & Gocker PaaS Integration**:
  - Dedicated Gocker view (`/api/gocker/overview`) displaying live connection status, available drivers (`compose`, `docker`, `process`), managed apps, and direct access URLs; read/action calls fall back to SSH loopback when Gocker binds to `127.0.0.1`.
  - Legacy Coolify UI and startup API calls have been removed from the dashboard in favor of Gocker (the live Coolify API client remains fail-closed when `COOLIFY_API_TOKEN` is not configured; legacy demo endpoints remain for tests).
  - Docker and script deployments support versioned releases, healthchecks and automatic rollback. Preparation, dependency install, build and script execution run in the isolated `opsdeck-runner`; Docker builds/runs go through the isolated `opsdeck-deployer` and a two-frontend restricted socket proxy. The dashboard never mounts the Docker socket and never executes project code in production.
- **Resource Isolation**:
  - Script workloads run under Landlock ABI >= 6 with project-only filesystem access, per-workload memory limits (`RLIMIT_AS`/Node heap + RSS watchdog), CPU affinity ceiling and userspace CPU throttling.
  - Docker workloads receive per-service memory/swap, CPU and PID limits, `no-new-privileges`, dropped dangerous capabilities, private project-local binds only and log rotation. Compose/Dockerfile inputs are re-validated by the deployer.
- **Live Hardware Telemetry & Host Identity**:
  - Real-time WebSocket stream (`/ws/telemetry`) with duplicate-connection guards and clean reconnect backoff.
  - Reads host `/etc/os-release` and `/etc/hostname` via read-only mounts so the dashboard shows the real host OS and hostname rather than container metadata.
  - Displays CPU usage/temperature/load average, RAM and swap, SSD breakdown, and live network RX/TX rates.
- **Streamlined 10-Section Navigation**:
  - *Controllo*: Panoramica, Centro Servizi (with live active count badge), Deploy & Gocker, Docker.
  - *Sistema*: Processi & Servizi, Terminale SSH, File Manager, Hardware.
  - *Gestione*: Storage & Backup, Sicurezza & Agenti.
- **Docker Container Management**:
  - Accurate live CPU % and RAM MiB metrics using parallel Engine API stats with safe timeouts and caching, plus log viewing and Step-Up protected actions.
- **Multi-Tab SSH Terminal (`xterm.js` + `asyncssh`)**:
  - Multiple interactive sessions with encrypted profiles at rest, TOFU/strict `known_hosts` verification, and 1-click connection testing.
- **Confined File Manager**:
  - Browse, create, upload, download, edit inline, and delete strictly within `ALLOWED_FILE_ROOTS`, isolating `.env`, SSH keys, and backups from AI agents.
- **Smart Database Detection & Backup CRUD**:
  - Live database status checks detect only actually deployed PostgreSQL/Redis containers alongside the always-online OpsDeck SQLite DB (`mi9_control.db`), eliminating false offline alerts.
  - Gracefully handles empty `/srv/projects` backups without firing spurious failures.
- **Multi-Layer Security**:
  - `scrypt` password hashing, `HttpOnly` session cookies, CSRF and `Origin` validation, JWT revocation on logout, single-use **Step-Up** authorization for destructive operations, scoped revocable agent tokens with per-slug ACLs, and persistent **Audit Log**.
  - Non-root runtime users for dashboard/runner/deployer, `cap_drop: ALL` on the application containers, no Docker socket in the dashboard, monitoring/deploy proxy separation on internal networks, runner-subnet rejection at the dashboard API, and Landlock isolation for project scripts.

## Screenshots

| Overview & Live Telemetry | Multi-Tab SSH Terminal |
| --- | --- |
| ![OpsDeck Overview](docs/screenshots/overview.png) | ![Multi-Tab SSH Terminal](docs/screenshots/terminal.png) |

| Security & AI Agent Hub (MCP) | Databases, Backups & Snapshots |
| --- | --- |
| ![Security and AI Agent Hub](docs/screenshots/security-agents.png) | ![Databases, Backups and Snapshots](docs/screenshots/backups.png) |

## Quick Start
1. Copy `.env.example` to `.env` and configure unique secrets:
   - `ADMIN_PASSWORD_HASH` (scrypt; when `.env` is read by Docker Compose, write each `$` as `$$`, e.g. `scrypt$$salt$$digest`) or a strong `ADMIN_PASSWORD` only for local development; `SECRET_KEY` (>= 32 random chars); `AGENT_API_KEY` is bootstrap-only and disabled by default (`ENABLE_BOOTSTRAP_AGENT_KEY=false`).
   - Required service tokens: `OPSDECK_RUNNER_TOKEN` and `OPSDECK_DEPLOYER_TOKEN` (random 32+ chars; 64 hex characters are generated in the production deployment).
   - Optional: `GOCKER_URL`, `GOCKER_API_TOKEN`, `GOCKER_PUBLIC_URL`, `COOLIFY_URL`, `COOLIFY_API_TOKEN`, Telegram alert settings.
   - UID/GID variables default to `1000`; `/srv/projects` and `./data` must be writable by that UID/GID.
2. Start or rebuild OpsDeck:
   ```bash
   docker compose config -q
   docker compose up -d --build --wait
   ```
   The stack contains `mi9-dashboard`, `opsdeck-runner`, `opsdeck-deployer` and the restricted `mi9-docker-proxy`; see `docs/ARCHITECTURE.md` for the four isolated networks and execution boundaries. The image is built from `python:3.12-alpine`, Node 22 Alpine runtime and Docker CLI 29.10.2; Docker Compose v5.8.1 is rebuilt with Go 1.27.5 and patched modules. The build needs network access to Docker Hub, npm, PyPI, GitHub and the Go module proxy.
3. Open `http://localhost:8088` (or your reverse-proxy / Tailscale HTTPS endpoint) and sign in.

### Development fallback

When `OPSDECK_RUNNER_URL` is empty (unit tests/development only), the dashboard falls back to local subprocess execution and local Docker CLI commands. Production deployments must configure both the runner and the deployer; live mode refuses to start with a runner but no deployer.

## Testing
- **Backend (`pytest`)**:
  ```bash
  PYTHONPATH=.:backend DEMO_MODE=true python3 -m pytest -q backend/tests/
  ```
- **Frontend (`vitest` & production build)**:
  ```bash
  cd frontend && npx vitest run src/__tests__/app.test.tsx && npm run build
  ```

## Documentation & Utility Scripts
- Architecture reference: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Installation, upgrade and post-reboot checks: [docs/INSTALLATION.md](docs/INSTALLATION.md)
- API reference: [docs/API.md](docs/API.md)
- CLI reference: [docs/CLI.md](docs/CLI.md)
- Security model and residual risks: [docs/SECURITY.md](docs/SECURITY.md)
- Troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- Advisory analysis: [docs/SECURITY-ADVISORIES-2026-12-26.md](docs/SECURITY-ADVISORIES-2026-12-26.md)
- Final audit: [docs/AUDIT-2026-12-26.md](docs/AUDIT-2026-12-26.md)
- Changelog: [CHANGELOG.md](CHANGELOG.md)
- AI agent operational playbook: [AGENTS.md](AGENTS.md)
- MCP server documentation: [mcp_server/README.md](mcp_server/README.md)
- Standalone CLI: [cli/mi9ctl.py](cli/mi9ctl.py) (`profile`, `doctor`, `push`, `rollback`)
- Post-install diagnostics: `bash scripts/mi9_doctor.sh`
- Post-reboot verification (after administrator reboot): `bash scripts/post_reboot_verify.sh`
