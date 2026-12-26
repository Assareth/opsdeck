# `mi9ctl` CLI

`cli/mi9ctl.py` talks to the OpsDeck REST API using a scoped agent token.

## Environment

| Variable | Meaning |
|---|---|
| `MI9_URL` | Base URL, default `http://127.0.0.1:8088`; only `http://`/`https://` accepted |
| `MI9_API_KEY` | Scoped token sent as `X-MI9-Key` (bootstrap key disabled by default) |

Use a token created in **Sicurezza & Agenti** or `POST /api/security/tokens` with only the required scopes.
Do not put tokens in command-line history or logs. The CLI redacts secrets in errors.

## Commands

```bash
export MI9_URL=http://127.0.0.1:8088
export MI9_API_KEY='mi9_tok_...'

python3 cli/mi9ctl.py profile                 # hardware, resources, occupied ports
python3 cli/mi9ctl.py projects                # registered projects
python3 cli/mi9ctl.py alerts                  # active alerts
python3 cli/mi9ctl.py doctor                  # server/agent diagnostics
python3 cli/mi9ctl.py logs <slug>             # latest project logs
python3 cli/mi9ctl.py push <dir> --slug <slug> --runtime docker|script \
  --version v1 --ports 18080:80 --health-url http://127.0.0.1:18080/ \
  --mem-mb 512 --cpus 0.75 [--env KEY=VALUE ...]
python3 cli/mi9ctl.py rollback <slug> [--version v1]
```

- `push` uploads a source directory (excluding `.git`, `node_modules`, `.venv`, `.env`, caches), deploys it
  and waits for the API result. Docker deploys go through the isolated deployer; script deploys run in the
  isolated runner.
- `rollback` defaults to the project's recorded previous version.
- Required scopes: `server:read` (profile/doctor), `projects:read` (projects/doctor), `alerts:read` (alerts),
  `logs:read` (logs), `files:write` + `env:write` + `projects:deploy` (push), `projects:rollback` (rollback).
- Slug ACLs apply to all project-specific calls: a token restricted to `allowed_slugs` receives `403` for
  other projects.
- The runtime image does not include `cli/mi9ctl.py`; run it from the repository with Python 3.10+ and
  `httpx` installed, or mount the repository into the image and run `python3 /repo/cli/mi9ctl.py`.

## Exit codes

`0` on success; non-zero on HTTP/auth/validation errors, with the API error detail printed to stderr.
