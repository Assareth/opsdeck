# OpsDeck API

## Base URL and authentication

- Base URL: `http://<host>:8088` (default; configured via `DASHBOARD_BIND_HOST` and `DASHBOARD_PORT`).
- Public health: `GET /api/health` returns `{"status":"ok","server":"...","mode":"live"}`.
- Admin session: `POST /api/auth/login` with JSON `{"username":"admin","password":"..."}` sets the
  `HttpOnly` `mi9_session` cookie and returns `csrf_token`. Cookie-authenticated `POST`/`PUT`/`DELETE`/`PATCH`
  requests must send `X-MI9-CSRF: <csrf_token>` and a same-origin `Origin`/`Referer` when present.
  Admin JWTs can alternatively be sent as `Authorization: Bearer <jwt>`.
- Logout: `POST /api/auth/logout` revokes the JWT.
- Step-up: `POST /api/auth/step-up` with `{"password":"...","action":"...","resource":"..."}` returns a
  single-use 90-second `step_up_token`. Destructive endpoints require `X-MI9-StepUp-Token`.
- Agent tokens: `X-MI9-Key: <token>` for `/api/agent/*` and selected read/write routes. Tokens are scoped
  (`server:read`, `projects:read`, `projects:deploy`, `projects:rollback`, `env:write`, `docker:read`,
  `docker:control`, `coolify:read`, `coolify:deploy`, `files:read`, `files:write`, `logs:read`,
  `alerts:read`, `alerts:write`) and may have `allowed_slugs`. Bootstrap `AGENT_API_KEY` is disabled by default.
- WebSockets (`/ws/telemetry`, `/ws/terminal`) use a single-use 30-second ticket from
  `POST /api/auth/ws-ticket` with `{"scope":"telemetry"|"terminal"}`; JWTs are not put in query strings.

## Main route groups

| Area | Endpoints |
|---|---|
| System | `GET /api/system/overview`, `/api/system/specs`, `/api/system/history` |
| Processes/services | `GET /api/processes`, `POST /api/processes/{pid}/signal` (step-up), `GET /api/services/inventory`, `/api/services/systemd`, inventory/service actions |
| Docker | `GET /api/docker/containers`, `GET /api/docker/containers/{id}/logs`, `POST /api/docker/containers/{id}/{action}` (proxy monitoring only) |
| Projects | `GET/POST /api/projects`, `GET /api/projects/{slug}/env`, `PUT /api/projects/{slug}/env`, `DELETE /api/projects/{id}` (step-up) |
| Workloads | `GET/POST /api/workloads`, `POST /api/workloads/{id}/{action}`, `GET /api/workloads/{id}/logs`, `DELETE /api/workloads/{id}` |
| Agent deploy | `POST /api/agent/projects/{slug}/upload` (multipart), `PUT /api/agent/projects/{slug}/env`, `POST /api/agent/projects/{slug}/deploy`, `POST /api/agent/projects/{slug}/rollback`, `GET /api/agent/projects/{slug}/status`, `/logs`, `GET /api/agent/server-profile`, `/doctor`, `/kit`, `POST /api/agent/register` |
| Security | `GET /api/security/scopes`, `/tokens`, `/audit`; `POST /api/security/tokens`; `DELETE /api/security/tokens/{id}` (step-up) |
| Ops/backups | `GET /api/ops/overview`, `POST /api/ops/backups`, `POST /api/ops/backups/{job_id}/run`, `POST /api/ops/backups/{job_id}/restore` (step-up), `DELETE /api/ops/backups/{job_id}` (step-up), quick links |
| Platform | `GET /api/platform/info`, `POST /api/platform/snapshot`, `POST /api/platform/restore` |
| Integrations | `GET /api/coolify/overview`, `POST /api/coolify/resources/{uuid}/{action}`, `POST /api/coolify/applications`, `GET /api/gocker/overview`, `POST /api/gocker/apps/{app_id}/{action}`, `GET /api/alerts`, `POST /api/alerts/evaluate`, `POST /api/alerts/{id}/ack`, `GET /api/ai/status`, `POST /api/ai/test`, `POST /api/ai/unload` |
| SSH | `GET/POST /api/ssh/profiles`, `POST /api/ssh/profiles/{id}/test`, `DELETE /api/ssh/profiles/{id}` (step-up), `WS /ws/terminal` |

## Deployment API

1. `POST /api/agent/projects/{slug}/upload` — multipart `file` (tar.gz/zip) and optional `version`.
   Returns `analysis` (`has_compose`, `has_dockerfile`, `is_frontend_build`, `recommended_runtime`, etc.).
2. Optional `PUT /api/agent/projects/{slug}/env` — JSON `{"env":{"KEY":"value"}}`; stored encrypted in SQLite
   and written to `0600` project `.env`.
3. `POST /api/agent/projects/{slug}/deploy` — JSON fields: `name`, `type`, `runtime`
   (`docker`|`script`|`coolify`), `version`, `url`, `health_url`, `ports` (host mapping list),
   `resource_limits` (`mem_mb`, `cpus`), `entrypoint`, `start_command`, `docker_container`, `coolify_uuid`,
   `description`.
   - `script`: preparation/build runs in the isolated runner; health checks use the runner loopback probe.
   - `docker`: the deployer validates compose/Dockerfile, builds with limits and starts the container(s)
     with CPU/memory/PID/capability limits. Healthcheck failure triggers automatic rollback when a previous
     release exists; otherwise the failed deploy is cleaned up.
4. `POST /api/agent/projects/{slug}/rollback` — JSON `{"version":"..."}` (empty = previous version).

Errors use HTTP status + `{"detail":"..."}`; secrets are redacted from returned errors. Limits:
uploads bounded by `MAX_UPLOAD_MB` (default 50), environment variables bounded by count/key/value sizes,
health URLs restricted to local/Docker bridge targets and declared project ports.

## Backups

- `POST /api/ops/backups/{job_id}/run` runs `sqlite_platform`, `tar_dir` (`/srv/projects`) or `postgres_docker`.
- `POST /api/ops/backups/{job_id}/restore` requires step-up, verifies recorded SHA-256 and restores into the
  configured data/projects directory; SQLite restores create a `pre_restore_*.db` safety copy. PostgreSQL dumps
  require manual restore and return `requires_manual_restore=true`.

## CLI and MCP

- CLI: see [CLI.md](CLI.md).
- MCP: see [`../mcp_server/README.md`](../mcp_server/README.md).
- OpenAPI schema and Swagger UI are protected by admin authentication in live mode (`GET /api/openapi.json`,
  `GET /api/docs`); this document and the router source remain the high-level reference.
