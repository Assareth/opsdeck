# Technical Architecture — OpsDeck

## 1. System Overview
OpsDeck is a unified control panel composed of:
- **Backend (`backend/app/`)**: FastAPI REST API, WebSockets (`/ws/telemetry`, `/ws/terminal`), `APScheduler`, Docker Engine SDK client, Gocker API client (`gocker_service.py`), unified host/container auto-discovery (`discovery_service.py`), `asyncssh` SSH client, alert engine, and SQLite (`WAL`) persistence.
- **Frontend (`frontend/src/`)**: React 18 SPA built with TypeScript, Vite, Tailwind CSS v3, Recharts, and `xterm.js`.
- **AI Agent Interface**:
  - Autonomous `/api/agent/*` endpoints protected by scoped, revocable tokens (`X-MI9-Key`).
  - Dedicated MCP server (`mcp_server/mi9_mcp_server.py`).
  - Standalone CLI (`cli/mi9ctl.py`).

### Host Volume Mounts (`docker-compose.yml`)
- `/var/run/docker.sock`: container inspection, live stats, and logs (optional `docker-socket-proxy` profile available).
- `/sys:/sys:ro` and `/proc:/host/proc:ro`: host CPU/temperature/uptime telemetry.
- `/etc/os-release:/host/etc/os-release:ro` and `/etc/hostname:/host/etc/hostname:ro`: real host OS and hostname display.
- `./data:/app/data`, `./ssh:/app/ssh:ro`, `/srv/projects:/srv/projects`: persistent database/backups, SSH keys, and managed projects.

---

## 2. Key Services & Routers
- **Unified Discovery (`routers/discovery.py`, `services/discovery_service.py`)**:
  - `GET /api/services/inventory`: cached (`TTL 15s`) discovery merging Docker containers, `systemd` user/system units, timers, cron jobs, standalone non-container processes, and Tailscale Serve routes.
  - `GET /api/services/inventory/{service_id}/logs`: reads container logs or `journalctl` output safely after strict regex ID validation.
  - `POST /api/services/inventory/{service_id}/{action}`: controls allowlisted units (`ALLOWED_SYSTEMD_UNITS`) and containers; `stop`/`restart` require a single-use Step-Up token.
  - Health model distinguishes `healthy`, `experiment`, `degraded`, `error`, and `inactive` (with explicit handling for successful `oneshot` units paired with active timers).
- **Gocker PaaS (`routers/gocker.py`, `services/gocker_service.py`)**:
  - `GET /api/gocker/overview`: cached Gocker status, version, available drivers, and managed apps (supports direct HTTP or SSH fallback when Gocker binds to loopback).
  - `POST /api/gocker/apps/{app_id}/{action}`: start/stop/restart Gocker apps with strict ID validation and Step-Up confirmation on destructive actions.
- **Docker Engine (`services/docker_service.py`)**:
  - Parallel `stats(stream=False)` sampling with 6s timeouts and 15s cache TTL for accurate CPU % and RAM MiB accounting (cgroup v2 `inactive_file` deduction).
- **Telemetry WebSocket (`routers/system.py`)**:
  - Single-use ticket auth (`POST /api/auth/ws-ticket`), 3s push interval, clean disconnect handling.
  - Paired with client-side reconnect guards in `App.tsx` to prevent overlapping connections.
- **Databases & Backups (`services/backups_db.py`)**:
  - Live mode checks only PostgreSQL/Redis containers that actually exist alongside OpsDeck SQLite (`mi9_control.db`), preventing dead TCP probes.
  - Empty `/srv/projects` backups complete cleanly with `status="success"`.

---

## 3. Persistence & Data Model (`backend/app/db.py`)
SQLite database at `${DATA_DIR}/mi9_control.db` (`PRAGMA journal_mode=WAL`, tracked in `schema_migrations`):
- `projects`: slug, type, runtime, current/previous version, release history, ports, `health_url`, resource limits, encrypted `.env` (`Fernet`).
- `workloads`: managed bots, scripts, and automations.
- `backups` & `backup_runs`: typed backup jobs (`sqlite_platform`, `tar_dir`, `postgres_docker`) and execution/restore history with SHA-256 checksums.
- `agent_tokens`: SHA-256 hashed scoped tokens with expiry and revocation.
- `audit_logs`: logins, failures, admin actions, SSH sessions, and service controls.
- `alerts`: deduplicated threshold/crash/backup alerts.
- `ssh_profiles`: encrypted SSH connection profiles.
- `telemetry_samples`: recent telemetry history.

---

## 4. Security & Isolation
- **Fail-closed (`DEMO_MODE=false`)**: refuses startup if default secrets are used.
- **Admin authentication**: `scrypt` salted hash + `HS256` JWT in `HttpOnly` cookie, sliding-window rate limiter.
- **Step-Up & CSRF**: destructive operations (service stop/restart, file delete, process signal, backup restore/delete) require `X-MI9-StepUp-Token` plus CSRF header (`X-MI9-CSRF`).
- **WebSocket auth**: single-use tickets (`POST /api/auth/ws-ticket`, TTL 30s) with no JWTs in query strings.
- **File Manager & Upload**: canonical symlink resolution confined to `ALLOWED_FILE_ROOTS` and zip-slip protection.
