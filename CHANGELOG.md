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
