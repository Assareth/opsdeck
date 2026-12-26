# Security Model

## Assets and trust boundaries

Assets: host filesystem and Docker daemon, SSH keys in `./ssh`, encrypted project `.env` values and the
SQLite database in `./data`, service tokens (`OPSDECK_RUNNER_TOKEN`, `OPSDECK_DEPLOYER_TOKEN`), admin
password hash/JWT signing key, Gocker/Coolify API tokens, project source code and persistent project data.

Actors: internet/LAN clients reaching the dashboard, agent tokens, untrusted project source/build scripts,
and a compromised workload. Trust boundaries:

1. Browser/LAN → `mi9-dashboard` (HTTP API, cookie/JWT/CSRF/step-up, rate limits).
2. `mi9-dashboard` → `opsdeck-runner` (authenticated internal HTTP, project-scoped cwd and environment).
3. `mi9-dashboard` → `opsdeck-deployer` (authenticated internal HTTP on `deploy_api_net`).
4. `opsdeck-deployer` → `mi9-docker-proxy` deploy frontend (separate internal network; no dashboard access).
5. `mi9-dashboard` → `mi9-docker-proxy` monitoring frontend (separate internal network; read/start-stop only).
6. Workload → runner container (Landlock, no Docker socket, no host `/proc`/`/sys`, no SSH/data mounts).

## Controls implemented

- **Unprivileged application containers**: dashboard, runner and deployer run as UID/GID 1000 with
  `cap_drop: ALL`, `no-new-privileges`, read-only rootfs for runner/deployer, memory/CPU/PID limits.
- **Docker socket isolation**: only `mi9-docker-proxy` mounts `/var/run/docker.sock:ro`. The dashboard has no
  socket mount and cannot reach the deploy frontend (`172.29.0.2:2375` is on `deploy_proxy_net` only).
  Monitoring frontend denies inspect/export/exec/build/create/prune/network-volume mutation; deploy frontend
  denies exec/attach/archive/export/update/commit/prune/auth/secrets/swarm/image export-push-delete and
  volume delete, while allowing compose build/up/down, container lifecycle and inspect/rename required by
  Compose v5 (reachable only by the deployer).
- **Runner sandbox**: Linux Landlock ABI >= 6 (fail closed if unavailable), project root rw, private tmp
  rw, system dirs (`/usr`, `/lib`, `/bin`, `/sbin`, `/etc`) read-only, no other project, no other
  `/proc/<pid>`, no runner logs, signal scoping, `PR_SET_NO_NEW_PRIVS`, `RLIMIT_NOFILE`, `RLIMIT_AS` for
  non-Node interpreters, Node heap cap, CPU affinity ceiling + userspace SIGSTOP/SIGCONT throttling, RSS
  watchdog kill. `/etc` is read-only for system certs/config; credentials and host mounts are absent.
- **Deployer validation**: paths derived from validated slug under `/srv/projects/<slug>/current`, symlink
  escape rejection, compose validation (no privileged/cap_add/devices/host namespaces/host bind mounts
  outside project/external networks or volumes/external_links/remote build contexts/build secrets/ssh/
  entitlements/reserved ports), Dockerfile guard against host/insecure/entitlement build flags, compose
  security override with selective capability drop, `no-new-privileges`, memory/swap/CPU/PID limits,
  matching `deploy.resources.limits`, log rotation and `mi9.managed`/`mi9.slug` labels. Docker operations
  are serialized.
- **Authentication/authorization**: scrypt admin hash, `HttpOnly` JWT cookie, CSRF double-submit + Origin/
  Referer checks, JWT revocation on logout, rate limiters, single-use 90s step-up for destructive actions,
  scoped revocable agent tokens hashed at rest with per-slug ACLs, bootstrap key disabled by default.
- **Credentials**: runner/deployer tokens are 64-hex random, required by live validation, compared in
  constant time, never passed to workloads/jobs (env keys starting `OPSDECK_RUNNER_` rejected). Gocker token
  is sent over HTTP to the configured endpoint or piped via SSH stdin for loopback fallback (not argv).
  Dashboard blocks requests from the runner subnet (`OPSDECK_RUNNER_SUBNET`, default `172.31.0.0/24`).
- **SSRF/input handling**: health URLs restricted to loopback/Docker bridge/single-label internal hosts and
  declared ports; metadata/link-local/reserved addresses rejected; runner probe restricts loopback/internal
  hosts, allowed ports, no credentials in URLs and no redirects. Archive extraction is confined to project
  roots with size/entry limits and symlink rejection where required; `.env`/SSH files excluded from project
  bundles.
- **Supply chain**: digest-pinned base images and Docker CLI, hashed Python lockfile, npm lockfile + `npm ci`,
  Docker Compose rebuilt from pinned v5.8.1 with Go 1.27.5 and patched modules, healthchecks use Python (no
  curl/openssh-client in runtime), SBOM and license notices checked in.

## Verification performed

- Negative unit tests for filesystem/process/token isolation, symlink escape, shell metacharacters, reserved
  env variables, SSRF/metadata/credential probe, deployer traversal/symlink/injection, runner subnet block.
- Live negative probes on the mini-PC: workload denied Docker socket, `/app/data`, SSH key, `/proc/1`,
  other project, runner logs, proxy networks, dashboard API, `setuid(0)`, signal to PID 1; monitoring/deploy
  proxy ACL bypass attempts (encoded paths, traversal, methods) all denied as expected.
- Gitleaks (candidate + history), Semgrep (`p/python`, `p/secrets`), OSV dependencies and OSV image scans.
  See `docs/SECURITY-ADVISORIES-2026-12-26.md` and the final audit.

## Residual risks and limitations

- Per-workload CPU is affinity + userspace throttling, not a kernel cgroup quota; the runner container has a
  2 CPU/1 GiB cgroup ceiling. Memory is `RLIMIT_AS`/Node heap plus a 50 ms RSS watchdog.
- Workloads share the runner container network namespace and egress; the dashboard rejects inbound calls from
  that subnet, but workloads can make outbound network connections needed for package installs.
- The proxy container runs as root (Docker socket owner) and is the trusted boundary; the deployer is
  trusted to run validated compose/Dockerfile operations. A compromised deployer can control Docker within
  the deploy frontend's allowed API surface.
- Compose builds use the legacy builder to honor `--memory`; there is no per-build CPU quota for compose
  (builds are serialized/time-bounded). Dockerfile builds apply memory/swap/CPU quota.
- `/etc` is readable (read-only) from workloads for system libraries/certs/config; it contains no host
  secrets in the runner container.
- Container image scanning currently reports one residual advisory (`GO-2026-4610`, Windows-only, local
  Compose build marked `(devel)`) and no OSV dependency findings; Alpine packages are refreshed with `apk
  upgrade --no-cache` at build time and should be rebuilt periodically.
- Full image bit-for-bit reproducibility is not guaranteed (Alpine repo updates and Go module download);
  frontend asset hashes are deterministic on the pinned Node image.
- Coolify live integration is fail-closed when unconfigured and was not tested against a real Coolify host.
