# Migrazione client agenti verso token scoped e revocabili

La chiave statica `AGENT_API_KEY` (bootstrap legacy) è disabilitata di default
(`ENABLE_BOOTSTRAP_AGENT_KEY=false`). Per i client esistenti (MCP, `mi9ctl`,
script REST) usare token con scope e scadenza, revocabili dalla UI o API.

## Procedura consigliata (senza interruzioni)

1. **Backup DB** prima della migrazione:
   ```bash
   cp /opt/opsdeck/data/mi9_control.db /opt/opsdeck/data/mi9_control.db.pre-migration
   ```
   (oppure usare il backup notturno già configurato).

2. **Creare un token dedicato per ogni client**, con il minimo insieme di scope
   e, se possibile, `allowed_slugs` ristretto ai progetti gestiti:
   ```bash
   docker compose exec mi9-dashboard python3 scripts/migrate_agent_tokens.py \
     --name opencode-prod \
     --scopes server:read,projects:read,projects:deploy,projects:rollback,files:write,env:write,logs:read,alerts:read \
     --allowed-slugs "mio-progetto,altro-progetto" \
     --expires-days 90
   ```
   Per un client in sola lettura usare solo `server:read,projects:read,logs:read,alerts:read`.
   Il token in chiaro viene stampato **una sola volta**; in DB resta solo l'hash.
   `--dry-run` valida nome/scope/slug senza creare nulla.

3. **Aggiornare il client** (non la dashboard):
   - MCP / `mi9ctl`: sostituire `MI9_API_KEY` in `~/.config/opencode/...`,
     `mcp_configs/*`, variabili d'ambiente del servizio client.
   - REST: sostituire l'header `X-MI9-Key`.
   - Nessun cambio a `MI9_URL`.

4. **Verificare** il nuovo token prima di rimuovere il vecchio:
   ```bash
   MI9_API_KEY="mi9_tok_..." python3 cli/mi9ctl.py profile
   MI9_API_KEY="mi9_tok_..." python3 cli/mi9ctl.py doctor
   ```
   Controllare in UI **Sicurezza & Agenti** che `last_used_at` sia aggiornato.

5. **Disabilitare il bootstrap**:
   - Assicurarsi che in `.env` sia presente `ENABLE_BOOTSTRAP_AGENT_KEY=false`
     (default del codice).
   - Rimuovere `AGENT_API_KEY` dal file `.env` o impostarlo a un valore casuale
     non utilizzato, quindi ricreare il container:
     `docker compose up -d --force-recreate mi9-dashboard`.
   - I client che falliscono con `401` stanno ancora usando la vecchia chiave:
     correggerli o revocare i token compromessi da **Sicurezza & Agenti**.

6. **Rotazione**: i token scadono dopo `--expires-days`; generarne di nuovi
   prima della scadenza e revocare i precedenti dalla UI/API
   (`DELETE /api/security/tokens/{id}` richiede step-up). Se un token viene
   esposto, revocarlo subito e generarne uno nuovo.

## Note di sicurezza

- Non mettere mai `MI9_API_KEY` in file versionati, log o output condivisi.
- Il token bootstrap abilita accesso pieno senza scope: usarlo solo come
  ponte temporaneo durante la migrazione.
- I token non possono superare gli scope concessi: es. un token `logs:read`
  non può fare deploy né leggere `.env`.
