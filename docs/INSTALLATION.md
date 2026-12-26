# Installation and Upgrade

## Prerequisites

- Linux host (tested on Ubuntu/Linux kernel 7.0 with Landlock ABI 8), Docker Engine 29.x with Compose v2/v5.
- A non-root user with Docker access; UID/GID defaults to `1000` (`OPSDECK_UID`, `OPSDECK_GID`,
  `OPSDECK_RUNNER_UID`, `OPSDECK_DEPLOYER_UID` can override).
- `/srv/projects` and `./data` writable by the configured UID/GID.
- For image builds: access to Docker Hub, npm registry, PyPI, GitHub and the Go module proxy (the Dockerfile
  builds the frontend, installs pinned Python wheels, and rebuilds Docker Compose v5.8.1 with Go 1.27.5).
- ~5 GB free disk, at least ~1.5 GB available RAM for builds.

## Fresh install

```bash
git clone <repo> opsdeck && cd opsdeck
# optional guided installer (on a host without an existing mi9-dashboard container):
# bash scripts/install_ubuntu.sh
```

If configuring `.env` manually:

```bash
cp .env.example .env
chmod 600 .env
```

Set at least:

```dotenv
ADMIN_USERNAME=admin
ADMIN_PASSWORD=
ADMIN_PASSWORD_HASH=scrypt$$<salt-hex>$$<digest-hex>   # every '$' written as '$$' in a Compose env file
SECRET_KEY=<64 random hex/alphanumeric chars>
DEMO_MODE=false
DASHBOARD_PORT=8088
DASHBOARD_BIND_HOST=127.0.0.1   # use 0.0.0.0 only behind a trusted network/reverse proxy
OPSDECK_RUNNER_TOKEN=<64 random hex chars>
OPSDECK_DEPLOYER_TOKEN=<64 random hex chars>
OPSDECK_RUNNER_SUBNET=172.31.0.0/24
OPSDECK_UID=1000
OPSDECK_GID=1000
OPSDECK_RUNNER_UID=1000
OPSDECK_RUNNER_GID=1000
OPSDECK_DEPLOYER_UID=1000
OPSDECK_DEPLOYER_GID=1000
PROJECTS_DIR=/srv/projects
DATA_DIR=/app/data
ENABLE_BOOTSTRAP_AGENT_KEY=false
AGENT_API_KEY=<random or disabled>
TERMINAL_ENABLED=true
SSH_HOST=host.docker.internal
SSH_PORT=22
SSH_USER=<host user>
SSH_KEY_PATH=/app/ssh/mi9_ed25519
SSH_KNOWN_HOSTS=/app/ssh/known_hosts
```

Generate the scrypt hash, for example with Python:

```bash
python3 - <<'PY'
import hashlib, secrets
pw = "replace-with-a-strong-password"
salt = secrets.token_bytes(16)
digest = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
print("scrypt$" + salt.hex() + "$" + digest.hex())
PY
```

`scripts/install_ubuntu.sh` generates the hash and service tokens and writes them escaped for Compose; it
also creates `./data`/`./ssh` permissions and runs the doctor. Do not commit `.env`.

## Start and verify

```bash
docker compose config -q
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:8088/api/health
bash scripts/mi9_doctor.sh
```

Services and networks: `mi9-dashboard`, `opsdeck-runner`, `opsdeck-deployer`, `mi9-docker-proxy` on four
isolated networks (see [ARCHITECTURE.md](ARCHITECTURE.md)). The dashboard has no Docker socket; the proxy has
two separated internal frontends.

## Upgrade and rollback

- Before upgrading, back up `./data/mi9_control.db` (or use the UI backup), `.env`, `/srv/projects`, and tag
  the current image (`docker tag mi9-control/dashboard:latest mi9-control/dashboard:<date>`).
- `docker compose build && docker compose up -d --wait` rebuilds the image (frontend, Python wheels, Alpine
  packages, patched Compose) and recreates containers. Compose project/container names are stable.
- If the new dashboard cannot become healthy, restore the previous image tag/compose and
  `docker compose up -d --wait`, then restore the DB snapshot only if a migration changed it.
- Project-level rollback is available through `POST /api/agent/projects/{slug}/rollback`, `mi9ctl rollback`,
  and the MCP tool `mi9_rollback_project`.

## Post-reboot verification

Docker restart policy is `unless-stopped` and the Gocker user service is lingering-enabled, but a full host
reboot must be performed by the host administrator. After reboot:

```bash
bash /opt/opsdeck/scripts/post_reboot_verify.sh
```

The script runs `docker compose config`, checks all four containers/restart policies, runner/deployer health,
proxy separation, Gocker user service, SQLite integrity and `scripts/mi9_doctor.sh`. The individual checks
are equivalent to:

```bash
bash /opt/opsdeck/scripts/mi9_doctor.sh
curl -fsS http://127.0.0.1:8088/api/health
docker ps --format '{{.Names}} {{.Status}}'
docker exec mi9-dashboard python3 -c "import urllib.request; print(urllib.request.urlopen('http://opsdeck-runner:8092/health').read().decode())"
docker exec mi9-dashboard python3 -c "import urllib.request; print(urllib.request.urlopen('http://opsdeck-deployer:8093/health').read().decode())"
```

Then sign in and verify projects/workloads, Gocker overview, and a small deploy/rollback. Script workloads
with `desired_state=running` and `auto_restart=1` are reconciled by the dashboard supervisor after reboot.

## Optional integrations

- **Gocker**: installed as a user service on the host and bound to `127.0.0.1:8000`; set
  `GOCKER_URL=http://host.docker.internal:8000` and `GOCKER_API_TOKEN`. Overview/actions fall back to SSH
  loopback when direct HTTP is unreachable. The Gocker token is passed over SSH stdin, not argv.
- **Coolify**: set `COOLIFY_URL` and `COOLIFY_API_TOKEN` only when a real Coolify instance is available.
  Without the token, overview returns `connected=false` and actions fail closed; no simulated success is
  returned. The live Coolify integration is not testable on a host where Coolify is not installed.
  See [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
