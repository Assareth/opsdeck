# Technical Architecture — OpsDeck

## 1. System Overview

OpsDeck is a unified control panel composed of:

- **Dashboard (`backend/app/`, container `mi9-dashboard`)**: FastAPI REST API, WebSockets (`/ws/telemetry`, `/ws/terminal`), `APScheduler`, Docker monitoring client, Gocker/Coolify API clients, unified discovery, `asyncssh` SSH client, alerts, backups and SQLite (`WAL`) persistence.
- **Isolated Runner (`backend/app/runner_service.py`, container `opsdeck-runner`)**: executes project preparation/build commands and persistent script workloads inside a Landlock sandbox. It has no database, SSH keys, Docker socket or host `/proc`/`/sys` mounts.
- **Isolated Deployer (`backend/app/deployer_service.py`, container `opsdeck-deployer`)**: validates compose files/Dockerfiles again and invokes the Docker CLI through the dedicated deploy frontend of the socket proxy. It has no direct Docker socket mount, no SSH keys and no database.
- **Restricted Docker Socket Proxy (`docker-socket-proxy/`, container `mi9-docker-proxy`)**: the only component mounting `/var/run/docker.sock` (read-only). It exposes two HAProxy frontends on separate internal networks: a monitoring/start-stop-only frontend and a deploy-only frontend.
- **Frontend (`frontend/src/`)**: React 18 SPA (TypeScript, Vite, Tailwind CSS v3, Recharts, xterm.js).
- **AI Agent Interface**: `/api/agent/*` with scoped revocable tokens, the MCP server (`mcp_server/mi9_mcp_server.py`), and the CLI (`cli/mi9ctl.py`).

## 2. Runtime Topology and Network Boundaries

| Network | Members | Egress | Purpose |
|---|---|---|---|
| `opsdeck_default` (bridge) | `mi9-dashboard` | yes | Published port `8088` and access to host services (`host.docker.internal`) such as Ollama/Gocker. |
| `opsdeck_docker_proxy_net` (`internal: true`, `172.28.0.0/24`) | `mi9-dashboard`, `mi9-docker-proxy` | no | Monitoring Docker API (`172.28.0.2:2375`): list/stats/logs and container start/stop/restart/kill only. Inspect, exec, build, create, prune and volume/network mutations are denied. |
| `opsdeck_deploy_proxy_net` (`internal: true`, `172.29.0.0/24`) | `opsdeck-deployer`, `mi9-docker-proxy` | no | Deploy Docker API (`172.29.0.2:2375`): compose build/up/down and Dockerfile build/run endpoints. Reachable only by the deployer. Exec, attach, archive, export, update, commit, prune, image export/push/delete and volume delete remain denied. |
| `opsdeck_deploy_api_net` (`internal: true`, `172.30.0.0/24`) | `mi9-dashboard`, `opsdeck-deployer` | no | Authenticated dashboard `->` deployer API (`/docker/deploy`, `/docker/down`). |
| `opsdeck_runner_net` (bridge, `172.31.0.0/24`) | `mi9-dashboard`, `opsdeck-runner` | yes | Authenticated dashboard `->` runner API (`/workloads/*`, `/jobs/run`, `/probe`). Workloads run in the runner network namespace and may use egress. The dashboard rejects any request whose source IP is in `OPSDECK_RUNNER_SUBNET` (default `172.31.0.0/24`), so workloads cannot call the dashboard API. |

The dashboard is **not** attached to `opsdeck_deploy_proxy_net` and cannot reach the deploy frontend. The deployer and runner are **not** attached to each other or to the monitoring proxy network. Docker socket access is limited to the proxy container and does not expose a host-mounted socket to the dashboard.

### Host volume mounts

- `mi9-dashboard`: `./data:/app/data` (rw), `./ssh:/app/ssh:ro`, `/srv/projects:/srv/projects` (rw), `/sys:/sys:ro`, `/proc:/host/proc:ro`, `/etc/os-release` and `/etc/hostname` (ro). No `/var/run/docker.sock`.
- `opsdeck-runner`: `/srv/projects:/srv/projects` (rw) only; root filesystem read-only; private tmpfs `/tmp` and `/app/data/runner-logs`.
- `opsdeck-deployer`: `/srv/projects:/srv/projects` (rw) only; root filesystem read-only; private tmpfs `/tmp`.
- `mi9-docker-proxy`: `/var/run/docker.sock:ro` and the HAProxy template (ro).

## 3. Isolated Execution and Deployment Lifecycle

### Script / Python / npm workloads

1. The dashboard uploads and verifies the release archive, writes the encrypted project `.env` (`0600`), validates ports/health URL and swaps the release directory into `/srv/projects/<slug>/current`.
2. Python virtualenv creation (`--without-pip --system-site-packages`, using the image's pinned system pip 26.3.1), `pip install`, `npm install`, `npm run build` and tree copies are sent as authenticated jobs to the runner (`POST /jobs/run`). Each job runs inside the same Landlock sandbox as persistent workloads.
3. The runner spawns a short-lived `runner_sandbox.py` wrapper that applies Linux Landlock ABI >= 6 (`project_root` rw, private tmp dir rw, system directories read-only, no other project, no other `/proc/<pid>`, no runner logs, signal isolation), sets `PR_SET_NO_NEW_PRIVS`, `RLIMIT_NOFILE`, `RLIMIT_AS` for non-Node interpreters, CPU affinity ceiling and then `execvp`s the command. The runner refuses to start if Landlock ABI < 6.
4. The dashboard never executes project commands in its own container when `OPSDECK_RUNNER_URL` is configured. The local subprocess path remains only as a development/test fallback when no runner is configured.

**Per-workload resource limits**

- Memory: `RLIMIT_AS` (Python/POSIX) and `--max-old-space-size` (Node) plus an aggregate RSS watchdog in the runner that sends `SIGKILL` when a workload tree exceeds `mem_mb`.
- CPU: CPU affinity ceiling (`ceil(cpus)` cores) plus userspace `SIGSTOP`/`SIGCONT` throttling accounting for all descendant PIDs. This is **not** a cgroup v2 per-workload `cpu.max` quota: the runner container has its own cgroup limit (`2` CPU / `1 GiB`), and per-workload quota is enforced in userspace because the container's cgroupfs is read-only. This limitation is documented as residual risk.
- Filesystem/process isolation: Landlock as described above.
- Credentials: the runner token is never passed to workloads/jobs (the dashboard sends only the project env; keys starting with `OPSDECK_RUNNER_` are rejected). The runner process itself runs with `PR_SET_DUMPABLE=0`.

### Docker workloads

1. The dashboard validates the compose file (shared `services/compose_guard.py`) and calls the deployer with the project slug, version, mode (`compose` or `dockerfile`), ports and resource limits.
2. The deployer derives all paths from `/srv/projects/<slug>/current`, rejects path traversal/symlinks, re-validates the compose file or Dockerfile, and generates a security override on the fly.
3. Compose override enforces, for every service: `cap_drop` baseline (`NET_RAW`, `MKNOD`, `SETPCAP`, `AUDIT_WRITE`, `SETFCAP`, `SYS_CHROOT`), `no-new-privileges`, `mem_limit`/`memswap_limit`/`cpus`/`pids_limit`, matching `deploy.resources.limits`, `json-file` log rotation and `mi9.managed=true` / `mi9.slug` labels. The baseline drops dangerous capabilities while keeping the standard capabilities ordinary images need to start (for example nginx requires `CHOWN`); `cap_add`, privileged mode, host namespaces, host bind mounts outside the project, external networks/volumes, `external_links`, build entitlements/remote contexts/SSH/secrets and reserved host ports are rejected.
4. Compose is built with the legacy builder (`DOCKER_BUILDKIT=0`) and `--memory <mem_mb>m` so the build memory cap is honored; service builds are serialized (`COMPOSE_PARALLEL_LIMIT=1`). `up` then runs with `--no-build --pull missing`. Compose v5 uses the proxy's `rename` endpoint during container recreation; it remains on the deploy-only frontend.
5. Dockerfile mode builds with `DOCKER_BUILDKIT=0`, `--memory`, `--memory-swap`, `--cpu-period`/`--cpu-quota` and `--ulimit nofile=1024:1024`, then runs the container with the same baseline capability drops, `no-new-privileges`, `pids_limit=256`, memory/swap and CPU limits and log rotation. The deployer serializes all Docker operations to keep the mini-PC responsive.
6. A deployer API call returns bounded stdout/stderr tails; the dashboard redacts secrets before surfacing errors. On a failed healthcheck with a previous release, the dashboard automatically re-deploys the previous version; if no previous release exists, it calls `/docker/down` to remove the failed container/compose project.
7. The deployer's own container is unprivileged (UID/GID 1000), `cap_drop: ALL`, `no-new-privileges`, read-only rootfs, `128 MiB`/`0.5 CPU`/`64 PIDs`.

### Monitoring-only Docker access

The dashboard talks to the monitoring frontend for listings, stats, logs and container lifecycle actions. The frontend denies `/containers/*/json` (inspect), env exposure, exec, build, create, prune, volume/network mutation and image export. The deployer uses the separate deploy frontend; the two frontends are bound to different static IPs on separate internal networks.

## 4. Key Services & Routers

- **Unified Discovery** (`routers/discovery.py`, `services/discovery_service.py`): `GET /api/services/inventory`, logs and Step-Up-protected actions; merges Docker, systemd, timers, cron, standalone processes and Tailscale routes.
- **Gocker** (`routers/gocker.py`, `services/gocker_service.py`): `GET /api/gocker/overview` and `POST /api/gocker/apps/{app_id}/{action}`. Reads use HTTP first and fall back to SSH loopback when Gocker is bound to `127.0.0.1`; actions use HTTP first with an SSH-loopback fallback. The Gocker token is passed over SSH stdin, not in process arguments. Live verification on the mini-PC: Gocker v0.4.1 is running on `127.0.0.1:8000`; overview is connected with drivers `compose`, `docker`, `process`; a nonexistent app action returns the real Gocker 404 (not a simulated success).
- **Coolify** (`routers/coolify.py`, `services/coolify_service.py`): backend integration remains available, but the current mini-PC intentionally does not run Coolify (Gocker is the active PaaS). With `COOLIFY_API_TOKEN` unset, overview returns `connected=false` and actions fail closed with `COOLIFY_API_TOKEN non configurato in modalità live`; no simulated success is returned. In live mode it uses the REST API v1 (`/api/v1/applications|services|databases|deploy`).
- **Docker Engine** (`services/docker_service.py`): uses the monitoring proxy only; parallel stats sampling, 15s cache, logs for exact container names and compose project names (matched through `com.docker.compose.project`).
- **Telemetry WebSocket**: single-use tickets, 3s push interval, reconnect guards.
- **Backups** (`services/backups_db.py`): `sqlite_platform`, `tar_dir` (`/srv/projects`, excluding `.git`, `node_modules`, `.venv`, `__pycache__`, `backups`) and `postgres_docker`; restore requires a single-use Step-Up token and verifies recorded SHA-256 checksums. `tar_dir` restore uses `safe_extract_archive` confined to the projects root. SQLite restore keeps a `pre_restore_*.db` safety copy.

## 5. Persistence & Data Model (`backend/app/db.py`)

SQLite at `${DATA_DIR}/mi9_control.db` (`WAL`, tracked in `schema_migrations`):
- `projects`: slug, type, runtime, current/previous version, release history, ports, `health_url`, resource limits, encrypted `.env` (`Fernet`).
- `workloads`: managed bots/scripts/automations, desired state, auto-restart, resource limits.
- `backups` / `backup_runs`: backup jobs, history, SHA-256 checksums.
- `agent_tokens`: SHA-256 hashed scoped tokens with expiry/revocation and slug ACLs.
- `audit_logs`, `alerts`, `ssh_profiles`, `telemetry_samples`.

## 6. Authentication, Authorization and Credentials

- **Fail-closed live mode**: refuses startup when default secrets are used or required services/tokens are missing (`validate_production_security`).
- **Admin password**: `scrypt` salted hash in `ADMIN_PASSWORD_HASH` (or plain `ADMIN_PASSWORD` only if no hash is set). In `.env` consumed by Docker Compose `env_file`, dollar signs in the hash must be written as `$$`; Compose unescapes them before passing the value to the container. The plain `ADMIN_PASSWORD` is left empty when a hash is set.
- **Sessions**: `HS256` JWT in `HttpOnly` cookie, CSRF double-submit (`X-MI9-CSRF`), Origin/Referer validation, revocation on logout, rate limiters for login/agent auth/step-up.
- **Step-Up**: destructive operations require a single-use 90s `X-MI9-StepUp-Token` minted by re-checking the admin password.
- **Agent tokens**: bootstrap `AGENT_API_KEY` is disabled by default (`ENABLE_BOOTSTRAP_AGENT_KEY=false`); scoped revocable tokens are hashed at rest; slug ACLs are enforced on agent routes; token creation requires admin JWT; revocation requires Step-Up.
- **Service tokens**: `OPSDECK_RUNNER_TOKEN` and `OPSDECK_DEPLOYER_TOKEN` are random 64-hex values generated at deploy time, required in `.env`, validated for length, compared in constant time, and never passed to project workloads.
- **SSH/Gocker**: dashboard SSH key is mounted read-only; SSH host-key verification is strict when `SSH_KNOWN_HOSTS` is set. Gocker token is stored in `.env` and in the Gocker config; it is also used by the dashboard over HTTP or piped via SSH stdin for loopback fallback. The Coolify token is absent by design while Coolify is not installed.

## 7. Legal and Attribution Artifacts

The repository contains draft legal documents (`LICENSE`, `COMMERCIAL-LICENSE.md`, `CLA.md`, `THIRD_PARTY_NOTICES.md`) that are **not published** and are **not legal advice**. The OpsDeck original code uses the draft `LicenseRef-OpsDeck-Personal-1.0` source-available personal license plus a separate commercial license; Apache-2.0 or other patent-granting licenses were intentionally not applied. Third-party components remain under their own licenses (notably `asyncssh` EPL-2.0 and `certifi` MPL-2.0, both used unmodified).

Attribution package:
- `sbom/opsdeck-image.cdx.json` — CycloneDX SBOM of the built runtime image.
- `sbom/opsdeck-frontend.cdx.json` — CycloneDX SBOM of the frontend lockfile (including dev tooling).
- `sbom/opsdeck-source.cdx.json` — source-manifest SBOM.
- `sbom/THIRD_PARTY_INVENTORY.md` — readable inventory derived from the SBOMs.
- `licenses/` — collected Python/npm notice texts, Alpine/Python SPDX license texts, container-image notices and common license texts.

**Requires professional legal review before publication**: license scope and enforceability (personal/domestic/educational vs commercial/SaaS/resale), patent rights reservation, commercial agreement terms, CLA wording and contributor ownership, warranty/liability limitations, governing law and jurisdiction, third-party redistribution obligations (Alpine Linux packages GPL/LGPL source availability, Node.js/Docker CLI/Compose notices, MPL-2.0/EPL-2.0), trademark and privacy/GDPR obligations if telemetry/alerts involve personal data, and export-control considerations. Technical artifacts do not replace that review.

## 8. Known Limits / Residual Risks

- Per-workload CPU in the runner is userspace throttling plus affinity, not a cgroup v2 `cpu.max` quota; a workload that forks rapidly can still contend within the runner container limits. Workload memory is enforced by `RLIMIT_AS`/Node heap plus an RSS watchdog (50 ms polling).
- The runner container has egress by design for package installs and project dependencies; workloads share that egress and the runner container's `1 GiB`/`2 CPU` cgroup ceiling. The dashboard blocks inbound API calls from the runner subnet.
- Compose builds run with the legacy builder to honor `--memory`; `docker compose build` has no per-build CPU quota flag. Builds are serialized and time-bounded, and runtime containers have enforced CPU/memory/PID limits.
- Docker socket access remains root-equivalent for the proxy container; the proxy is minimized to two internal frontends. The deployer is trusted to run validated project build/run operations, while the dashboard has no create/build/exec capability.
- The runtime base image `python:3.12-alpine` is pinned by digest and upgraded with `apk upgrade --no-cache` during build; Python runtime packages are pinned by `backend/requirements.lock` (pip 26.3.1, psutil 7.2.2, requests 2.34.2). Node 22.24.0 Alpine is pinned by digest. Docker CLI 29.10.2 is pinned by digest; Docker Compose v5.8.1 is rebuilt in the Dockerfile with Go 1.27.5 and patched Go modules (`x/net 0.64.0`, `x/crypto 0.60.0`, OpenTelemetry 1.47.0). The final image scanner reports one residual advisory (`GO-2026-4610`, Windows-only, from the local Compose build marked `(devel)`); see `docs/SECURITY-ADVISORIES-2026-12-26.md` and the final audit.
- Container image build is not bit-for-bit reproducible across hosts/time: Alpine repositories advance (`apk upgrade`) and the Compose rebuild downloads pinned Go modules from the Go proxy. Base digests, Python lockfile hashes, Node/npm lockfile and Go module versions are pinned; frontend asset output is deterministic across repeated builds on the pinned Node image.
- A full mini-PC host reboot could not be executed from the unprivileged session used for verification; a cold stack restart (`docker compose down` + `up -d --wait`) and workload reconciliation were verified. The host reboot check must be run by the host administrator (see final audit).
- Coolify live integration cannot be verified on this mini-PC because Coolify is not installed; the unconfigured path fails closed. Gocker is installed and verified live.

## 9. Verification Commands (summary)

```bash
# Stack configuration and health
docker compose config -q
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:8088/api/health

# Backend tests (current image has all deps)
docker run --rm -v /opt/opsdeck:/repo:ro -w /repo/backend mi9-control/dashboard:latest \
  python3 -m pytest -q -p no:cacheprovider

# Frontend deterministic build and tests
docker run --rm -v /opt/opsdeck/frontend:/fe -w /fe node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e \
  sh -ec 'npm ci && npm test && npm run build'
```
