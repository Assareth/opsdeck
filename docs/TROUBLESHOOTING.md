# Troubleshooting

## Quick diagnostics

```bash
cd /opt/opsdeck
docker compose ps
bash scripts/mi9_doctor.sh
curl -fsS http://127.0.0.1:8088/api/health
docker logs --tail 100 mi9-dashboard
docker logs --tail 100 opsdeck-runner
docker logs --tail 100 opsdeck-deployer
docker logs --tail 100 mi9-docker-proxy
```

## Dashboard not healthy

- `docker compose config -q` to validate `.env` interpolation; missing `OPSDECK_RUNNER_TOKEN` or
  `OPSDECK_DEPLOYER_TOKEN` blocks Compose with `:?set ...`.
- Live mode refuses default/insecure secrets. Check `docker logs mi9-dashboard` for
  `Avvio bloccato in modalità produzione/live`.
- `ADMIN_PASSWORD_HASH` must have `$` escaped as `$$` in a Compose `env_file`. Verify inside the container:
  `docker exec mi9-dashboard python3 -c "from app.config import get_settings; print(len(get_settings().admin_password_hash))"` (104 for scrypt hash).
- Port 8088 already in use: change `DASHBOARD_PORT` (and `CORS_ORIGINS`).

## Login fails

- Confirm the password matches `ADMIN_PASSWORD_HASH`; plain `ADMIN_PASSWORD` is ignored when a hash is set.
- Clear leftover CSRF/session cookies or use `POST /api/auth/login` with JSON.
- Many failed attempts can trigger the login rate limiter; wait or restart the dashboard.

## Runner / script deploy fails

- Check `http://opsdeck-runner:8092/health` from the dashboard and `docker logs opsdeck-runner`.
- `Isolamento Landlock ABI >= 6 non disponibile`: the host kernel/container runtime lacks Landlock ABI 6;
  the runner fails closed. Use a compatible Linux kernel.
- Jobs use the project root under `/srv/projects/<slug>`; a cwd of `/srv/projects` is rejected (403).
- Ensure `/srv/projects` and `./data` are writable by the configured UID/GID (default 1000:1000).
- For script health failures, the probe runs from the runner namespace; bind the script to `127.0.0.1` and
  declare the port in `ports`/`health_url`.
- Package installs need runner egress to PyPI/npm; check DNS/network from `opsdeck-runner`.

## Docker deploy fails

- Check `docker logs opsdeck-deployer` and `docker logs mi9-docker-proxy` (HAProxy logs denied paths with 403).
- `Deployer isolato HTTP 403` usually means compose validation rejected a privileged flag, host mount outside
  the project, external network/volume, reserved port, or a Dockerfile with `RUN --network=host`/insecure
  entitlements. See `backend/app/services/compose_guard.py`.
- Compose v5 recreates containers using `/containers/{id}/rename`; the deploy frontend allows rename but denies
  exec/archive/export/update/commit/prune. Do not bypass the proxy by mounting the Docker socket into the
  dashboard.
- Build failures with missing base images: the deployer runs `docker compose up --no-build --pull missing`;
  ensure the host Docker daemon can pull the image and has disk space.
- On failed first deploy without a previous release, the dashboard calls `/docker/down` to clean up; if a
  failed container remains, check `docker ps -a` and remove the project container/network explicitly.

## Proxy / monitoring errors

- `GET http://docker-socket-proxy:2375/containers/json` should return `200`; inspect/create/exec must return
  `403`. If the dashboard reports Docker unavailable, check `docker logs mi9-docker-proxy` for HAProxy config
  errors (template mount, static IP/subnet conflicts).
- To change proxy ACLs, edit `docker-socket-proxy/haproxy.cfg.template` and
  `docker compose up -d --force-recreate docker-socket-proxy`.

## Gocker shows disconnected

- Gocker normally binds `127.0.0.1:8000`; direct HTTP from the container to `host.docker.internal:8000` may
  fail. The service falls back to SSH loopback using the configured SSH profile/key. Verify:
  `curl -sS http://127.0.0.1:8000/healthz` sul host e, dal dashboard, `GET /api/gocker/overview`;
  il test SSH integrato è `POST /api/ssh/profiles/env-host/test` (asyncssh, nessun client OpenSSH necessario
  nell'immagine).
- Ensure `GOCKER_API_TOKEN` matches the Gocker token and `SSH_KNOWN_HOSTS` contains the host key.
- Gocker actions require a valid app id; a nonexistent app returns a real Gocker 404 (API 503).

## Coolify shows disconnected

- Expected when Coolify is not installed/configured: `GET /api/coolify/overview` returns `connected=false`,
  `COOLIFY_API_TOKEN non configurato`, and actions return `502`. This is fail-closed, not a simulated success.
- To use Coolify, point `COOLIFY_URL`/`COOLIFY_API_TOKEN` at a real reachable Coolify instance and run the
  live integration test.

## Backups and restore

- `bkp-projects` (tar_dir) requires `/srv/projects`; an empty directory reports success with size 0.
- SQLite restore verifies the recorded SHA-256 and writes a `pre_restore_*.db` safety copy; restoring an old
  snapshot also reverts DB rows created after that snapshot (e.g. newer backup history). Re-run backups after
  restore if needed.
- PostgreSQL dump restore is manual (`requires_manual_restore=true`); the dashboard does not execute host
  `docker exec` because the dashboard has no Docker socket. Use a host-side restore command.

## After host reboot

`docker compose` containers use `restart: unless-stopped`; Gocker is a lingering user service. If something
does not come back:

```bash
docker compose up -d --wait
systemctl --user status gocker.service
bash /opt/opsdeck/scripts/mi9_doctor.sh
```

Script workloads with `desired_state=running` and `auto_restart=1` are reconciled by the dashboard supervisor
within ~15 seconds; check `docker logs mi9-dashboard`.

## Image build failures

- The Dockerfile needs network access to Docker Hub, npm, PyPI, GitHub and the Go module proxy (Compose is
  rebuilt from v5.8.1 source with Go 1.27.5). If a base digest is no longer available, update the pinned
  digests deliberately and rerun tests/scans.
- `alpine apk upgrade` applies current Alpine security updates at build time; rebuilding periodically is
  recommended.
