# MI9 MCP Server

Server MCP ufficiale per collegare coding agent esterni (Codex, OpenCode, PI Code Agent, DeepSeek Harness, ecc.) al tuo Mini PC **MI9**.

## Requisiti
Usa il Python virtualenv del progetto (`backend/.venv`) o qualsiasi Python >= 3.11 con `mcp==2.3.0` e `httpx`:
```bash
export MI9_URL="http://IP-DEL-TUO-MI9:8088"
export MI9_API_KEY="mi9_tok_..."
python mcp_server/mi9_mcp_server.py
```

## Tool esposti

Tutti i tool espongono le quattro annotazioni MCP (`readOnlyHint`, `destructiveHint`,
`idempotentHint`, `openWorldHint`) come richiesto dalla specifica MCP:

| Tool | readOnly | destructive | idempotent | openWorld | Note |
|---|---|---|---|---|---|
| `mi9_get_server_profile` | true | false | true | false | Profilo hardware/risorse del server gestito |
| `mi9_analyze_local_project` | true | false | true | false | Analisi locale pre-upload |
| `mi9_upload_project` | false | true | false | false | Crea/sostituisce una release sul server |
| `mi9_set_project_env` | false | true | true | false | Riscrive `.env` cifrato (stesso input → stesso stato) |
| `mi9_deploy_project` | false | true | false | true | Avvia/ristoppa workload, build con accesso a registry/package network |
| `mi9_rollback_project` | false | true | false | true | Rischiera release e riavvia il deploy |
| `mi9_list_projects` | true | false | true | false | Lettura registry progetti |
| `mi9_get_project_status` | true | false | true | false | Lettura stato progetto |
| `mi9_get_project_logs` | true | false | true | false | Lettura log (segreti redatti) |
| `mi9_list_coolify` | true | false | true | true | Interroga API Coolify configurata |
| `mi9_coolify_action` | false | true | false | true | start/stop/restart/deploy su risorsa Coolify |
| `mi9_list_docker` | true | false | true | false | Elenco container Docker locali |
| `mi9_list_alerts` | true | false | true | false | Lettura alert locali |

### Note operative
- `mi9_deploy_project` e `mi9_rollback_project` passano dagli stessi confini isolati dell'API: script/build nel runner sandbox, Docker nel deployer validato; nessun comando di progetto viene eseguito nella dashboard.
- `mi9_coolify_action` fallisce con errore controllato quando `COOLIFY_API_TOKEN` non è configurato (nessuna simulazione di successo).
- Per il deploy usare un token con `files:write`, `env:write`, `projects:deploy`, `projects:rollback`, `logs:read` e gli slug consentiti.

### Sicurezza delle credenziali
- `MI9_API_KEY` viene letto solo da variabile d'ambiente e inviato esclusivamente nell'header `X-MI9-Key`.
- I messaggi di errore dei tool vengono redatti (token, pattern `password=`, `token=`, `Bearer ...`) e non includono mai la chiave.
- `mi9_upload_project` esclude `.env*`, directory `.ssh/.aws/.gnupg/.kube`, chiavi private e symlink, con limiti di file/dimensione; `inspect_local_project` non elenca file sensibili.
