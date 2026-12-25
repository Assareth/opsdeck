# Changelog

All notable changes to **OpsDeck** are documented in this file.

## [2026-12-25] — Gocker Integration, Unified Service Discovery & UX Overhaul

### Added
- **Unified Service Discovery (`Centro Servizi`)**:
  - New backend service (`backend/app/services/discovery_service.py`) and router (`backend/app/routers/discovery.py`) exposing `/api/services/inventory`, `/api/services/inventory/{id}/logs`, and Step-Up protected `/api/services/inventory/{id}/{action}`.
  - Automatically discovers Docker containers, `systemd` user/system units, timers, cron jobs, standalone processes, and Tailscale Serve routes.
  - 5-state health classification (`healthy`, `experiment`, `degraded`, `error`, `inactive`) with active HTTP probing and clean distinction between completed `oneshot` jobs, active timers, and failures.
  - Filters out containerized processes using `/proc/<pid>/cgroup`, excludes stock `iscsi.service`, and strips shell redirections from cron command labels.
- **Gocker PaaS Integration**:
  - New backend service (`backend/app/services/gocker_service.py`) and router (`backend/app/routers/gocker.py`) exposing `/api/gocker/overview` and Step-Up protected `/api/gocker/apps/{id}/{action}`.
  - Dedicated **Deploy & Gocker** view replacing the legacy Coolify UI while keeping backend demo routes compatible for tests.
- **Automated Tests**:
  - Added `backend/tests/test_discovery_and_gocker.py` covering categorization, `oneshot`/timer classification, standalone bot detection, ID validation, swap telemetry, critical unit guards, and discovery/Gocker endpoints.

### Changed
- **UI & Navigation Redesign**:
  - Streamlined sidebar from 12 to 10 logical entries across 3 groups (*Controllo*, *Sistema*, *Gestione*) with live active service count badge and improved accessibility (`<nav aria-label>`, `aria-current`, `aria-pressed`, `aria-expanded`).
  - Redesigned `OverviewPage` with live 5-state service summary strip, anomaly bar, all Tailscale web quick links, real infrastructure cards (*Gocker PaaS*, *Container Docker*, *Stack AI & Agenti*, *Database & Backup*), and real-time CPU/RAM chart.
  - Updated `App.tsx` to remove startup fetches for Coolify and Ollama, fetch `/api/gocker/overview`, redirect `#/coolify` to `#/gocker`, and display load errors only when core telemetry fails.
  - Cleaned Coolify badges, labels, and categories from `DockerPage`, `StorageOpsPage`, and `CommandPalette`.
- **Host Metadata & Swap Telemetry**:
  - Mounted host `/etc/os-release` and `/etc/hostname` read-only in `docker-compose.yml` and updated `system_monitor.py` so OpsDeck displays the actual host OS and hostname instead of container defaults.
- **Database Status & Backup Reliability**:
  - `backups_db.py` in live mode now probes PostgreSQL/Redis only when matching containers exist, avoiding dead TCP timeouts and false offline cards.
  - Empty `/srv/projects` directory backups now succeed cleanly instead of firing critical alerts.
- **AI Stack Alignment**:
  - Removed obsolete legacy `agent-supervisor` references from `config.py`, `discovery_service.py`, and `OverviewPage.tsx` to reflect the streamlined 2-service AI stack (`opencode-server` + `opencode-orchestrator`).

### Fixed
- **WebSocket `/ws/telemetry` stability**: added duplicate-connection guard in `App.tsx` and graceful disconnect handling in `routers/system.py`.
- **Docker stats reporting `0.0% / 0.0 MB`**: increased Docker Engine client/future timeouts from `2s/4s` to `6s` so all running containers report accurate CPU and RAM usage.
- **Repository hygiene**: hardened `.gitignore` to exclude `.env.bak`, `*.bak`, `*.bak_*`, `data/`, and `ssh/`.

## [Previous] — `139aa1e`
- Added OpsDeck dashboard screenshots to README and completed project rename from MI9 Control to OpsDeck.
