# Changelog

All notable changes to **OpsDeck** are documented in this file.

## [Unreleased] — Mobile-Responsive UI Redesign

### Added
- **Bottom navigation bar on mobile (`< 1024px`)** with one-hand thumb-zone access to `Home`, `Servizi` (with live badge count), `Docker`, `SSH`, and `Altro` (opens the full collapsible drawer). Automatically hidden on short landscape screens (`max-height: 460px`).
- **iOS/Android viewport & safe-area polish**: `viewport-fit=cover`, `theme-color`, `apple-mobile-web-app-capable`, `env(safe-area-inset-*)` padding, `100dvh` drawers/modals, `touch-action: manipulation`, and `16px` mobile input font sizing to prevent iOS Safari auto-zoom.
- **Touch shortcut bar in SSH Terminal (`< md`)**: quick buttons for `Ctrl+C`, `Tab`, `Esc`, `↑`, `↓`, and `Enter`.
- **Reusable `.responsive-card-table` CSS** turning data tables into scannable stacked cards on narrow viewports (`< 680px` container width) without losing any column or action.

### Changed
- **Navigation shell (`Layout.tsx`)**: replaced the 3 stacked mobile bars (header + chip strip + breadcrumb) with a single compact sticky header (`>= 40px` touch targets) + slide-over drawer + bottom nav bar; desktop layout (`>= 1024px`) preserved unchanged.
- **Toast positioning (`App.tsx`)**: lifted to `bottom-24` on mobile so notifications never collide with the bottom nav bar.
- **All pages optimized for 320–480px**:
  - `OverviewPage`: 2×2 KPI grid above the fold, full-width primary CTA + 2-column secondary actions, clean Recharts axis ticks/margins (`width={40}`, `minTickGap={28}`).
  - `ServicesCenterPage`: 3-column mobile KPI grid, touch-friendly action buttons, and proper `.glass-input` styling (fixed previously unstyled white search box).
  - `DockerPage`, `ProcessesPage`, `FileManagerPage`, `StorageOpsPage`, `SecurityAgentsPage`: converted tables to stacked mobile cards with full-width/flex action bars; horizontally scrollable filter/MCP tab strips.
  - `TerminalPage`: fixed SSH profile `<select>` horizontal overflow (`+167px` @320px / `+97px` @390px → `0px`), single-row scrollable quick commands, dynamic `100dvh` height, compact mobile font size (`11px`).
  - `CoolifyProjectsPage`, `HardwarePage`, `WorkloadsPage`: mobile-friendly grids, wrapping key/value rows, and `max-h-[90dvh]` scrollable modals.
- **Mobile GPU performance**: lighter `backdrop-filter` blur on `<= 640px` screens (disabled on nested `.glass-inner` cards) to keep scrolling smooth and RAM/CPU usage low.

### Verified
- `tsc && vite build` passed (zero errors, zero new dependencies, CSS `7.77 kB` gzip).
- `vitest run src`: 7/7 tests passed.
- Playwright multi-viewport audit across 10 pages, 8 viewports (`320, 360, 390, 412, 430, 768, 1024, 1920`), landscape (`844×390`, `667×375`), and virtual-keyboard height (`390×480`): `0` JS errors, `0` portrait horizontal overflow hits (down from `3`), small touch targets reduced from `425` to `73` (`gocker=0`, `docker=0`, `processes=0`, `overview=1`; remaining are mostly `16×16` checkboxes inside `≥44px` `<label>` rows). Note: `docker` showed a minor `+5px` horizontal overflow only in `667×375` landscape.
- Live SSH WebSocket verified (`Connesso`, 6 touch shortcut keys present, bottom nav hidden in landscape).
- Live deployment verified healthy on mini-PC (`mi9-dashboard`).

## [Unreleased] — MCP compliance & security hardening (M8ven Trust Index)

### Added
- MCP tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) on all 13 tools, with per-tool rationale documented in `mcp_server/README.md`.
- Backend regression tests for MCP annotations, compose path/privilege validation, agent project-log isolation and redaction, SSRF health URL ranges, audit-log redaction, and MCP client secret exclusion/limits.

### Security
- **Compose validation hardened**: blocks relative/absolute/host bind mounts outside the project, `${VAR}` interpolation in path/port/namespace fields, remote build contexts, `env_file`/`secrets`/`configs` host paths outside the project, top-level bind `driver_opts`, reserved host ports, `network_mode`/`pid`/`ipc`/`uts`/`cgroup` host or container namespaces, `volumes_from`, `extends`, `include`, and unsafe `security_opt` values.
- **Agent isolation**: scoped agent tokens now enforce slug ACL even when `slug` is omitted at registration; cannot register protected/foreign Docker containers, paths or commands outside their slug directory; project log access blocks protected/foreign containers and redacts sensitive project `.env` values (keys matching secret/token/password/api-key/credential/auth/private).
- **API/audit hygiene**: centralized audit-log redaction, MCP client error redaction and `MI9_URL` validation, stricter secret exclusions and file/size limits in MCP uploads, stricter health_url SSRF filtering (Docker bridge range only, single-label internal hosts, platform control ports reserved, declared project ports required), redacted Gocker error details, bounded `.env` variable count/key/value lengths.
- Bootstrap agent key (`AGENT_API_KEY`) is now disabled by default (`ENABLE_BOOTSTRAP_AGENT_KEY=false`); production/test opt-in is explicit, scoped revocable tokens are the default path. `.env.example` documents this.


### Added (source-available licensing drafts & isolated runtime)
- Draft legal documents (not yet published; pending legal review): `LICENSE` (OpsDeck Source-Available Personal License 1.0, no patent license granted, all patent rights reserved, no automatic conversion), `COMMERCIAL-LICENSE.md`, `CLA.md`, `THIRD_PARTY_NOTICES.md`; `frontend/package.json` license set to `SEE LICENSE IN LICENSE`.
- Isolated `opsdeck-runner` service (`backend/app/runner_service.py`): authenticated internal API, dedicated container/network, non-root UID, read-only rootfs, `cap_drop: ALL`, `no-new-privileges`, tmpfs logs, no SSH keys/Docker socket/host proc/sys mounts, Landlock workload isolation, workload memory limits (`RLIMIT_AS`/Node heap + RSS watchdog) and CPU quota via affinity + userspace throttling.
- Runner job API (`POST /jobs/run`) and loopback probe API (`POST /probe`): Python venv/pip, npm install/build and project tree copies execute in the runner sandbox; script healthchecks are probed from the runner network namespace.
- Isolated `opsdeck-deployer` service (`backend/app/deployer_service.py`, `services/compose_guard.py`): non-root, read-only rootfs, no Docker socket mount, authenticated internal API, re-validates compose files/Dockerfiles, enforces selective capability drop/no-new-privileges/memory/swap/CPU/PID limits and serializes Docker operations. Dashboard no longer executes Docker CLI commands in production.
- Two-frontend Docker socket proxy (`docker-socket-proxy/haproxy.cfg.template`): monitoring-only frontend (`172.28.0.2:2375`, dashboard) and deploy-only frontend (`172.29.0.2:2375`, deployer) on separate internal networks; compose containers are matched by `com.docker.compose.project` for logs/control.
- `OPSDECK_DEPLOYER_URL`/`OPSDECK_DEPLOYER_TOKEN` configuration with fail-closed live validation; dashboard blocks requests from the runner subnet (`OPSDECK_RUNNER_SUBNET`).
- Gocker loopback fallback now covers both overview and app actions; the Gocker token is passed over SSH stdin instead of process arguments.
- `.env.example` documents hash escaping (`$$` in Compose env files), runner/deployer tokens and runner subnet.
- Orchestrator supports remote runner (`OPSDECK_RUNNER_URL`/`OPSDECK_RUNNER_TOKEN`, fail-closed validation in live mode) with local fallback for dev/tests.
- `scripts/migrate_agent_tokens.py` and `docs/AGENT_TOKEN_MIGRATION.md` for migrating clients from legacy bootstrap key to scoped revocable tokens.
- `.gitleaks.toml` allowlist for test fixtures.
- Dockerfile migrated from Debian slim to `python:3.12-alpine` (digest pinned) with `apk upgrade --no-cache`, Node 22.24.0 Alpine runtime, Docker CLI 29.10.2 (digest pinned) and Docker Compose v5.8.1 rebuilt from upstream source with Go 1.27.5 + patched Go modules; healthchecks use Python; pip pinned to 26.3.1 with ensurepip bundled wheel removed; psutil 7.2.2 and requests 2.34.2 pinned; project venvs use `--without-pip --system-site-packages`. Image size reduced from ~615 MB to ~523 MB; OSV image advisories reduced from 131 unique to 1 residual Windows-only advisory (see `docs/SECURITY-ADVISORIES-2026-12-26.md`).
- Removed unused imports/dead assignments across backend modules; `requests` declared as a direct dependency.
- SBOM/license package completed: updated image/frontend SBOMs, inventory, upstream notices for npm packages without bundled license files, Node.js/Docker CLI/proxy/HAProxy notices.

### Security dependency upgrades (OSV-Scanner)
- Upgraded vulnerable Python dependencies: FastAPI 0.115.6→0.168.5, Starlette transitive→1.11.2, PyJWT 2.10.1→2.15.1, asyncssh 2.19.0→2.25.0, cryptography 44.0.0→51.0.1, python-multipart 0.0.20→0.37.0, pytest 8.3.4→9.2.0.

### Fixed
- Async test no longer skipped (decorator restored); full suite now runs all tests including async Ollama error test.
- Semgrep findings resolved (owner-only permissions on runner log dir and extracted executables).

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
