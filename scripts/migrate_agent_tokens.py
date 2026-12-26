#!/usr/bin/env python3
"""Create a scoped, revocable agent token for migrating legacy bootstrap clients.

Run inside the OpsDeck backend environment (or container). The raw token is
printed once to stdout and only its SHA-256 hash is stored in SQLite.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db import db  # noqa: E402
from app.security import ALL_AGENT_SCOPES, generate_agent_token  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a scoped revocable OpsDeck agent token")
    parser.add_argument("--name", required=True, help="Client/agent name (e.g. opencode-prod)")
    parser.add_argument("--scopes", required=True, help="Comma-separated scopes, e.g. server:read,projects:read,logs:read")
    parser.add_argument("--allowed-slugs", default="", help="Comma-separated slug allowlist (empty = all slugs)")
    parser.add_argument("--expires-days", type=int, default=90, help="Token lifetime in days (0 = no expiry)")
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs without creating the token")
    args = parser.parse_args()

    name = args.name.strip()
    if len(name) < 2 or len(name) > 60:
        print("ERRORE: --name deve avere 2-60 caratteri", file=sys.stderr)
        return 2
    scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]
    if not scopes or any(s not in ALL_AGENT_SCOPES for s in scopes):
        invalid = [s for s in scopes if s not in ALL_AGENT_SCOPES]
        print(f"ERRORE: scope non validi: {invalid or 'vuoto'}. Validi: {ALL_AGENT_SCOPES}", file=sys.stderr)
        return 2
    slugs = [s.strip().lower() for s in args.allowed_slugs.split(",") if s.strip()]
    expires_at = None
    if args.expires_days and args.expires_days > 0:
        expires_at = (datetime.now(timezone.utc) + timedelta(days=args.expires_days)).isoformat(timespec="seconds")
    if args.dry_run:
        print(json.dumps({"dry_run": True, "name": name, "scopes": scopes, "allowed_slugs": slugs, "expires_at": expires_at}, indent=2))
        return 0

    raw, tok_hash, prefix = generate_agent_token()
    meta = db.create_agent_token(name, tok_hash, prefix, scopes, expires_at, allowed_slugs=slugs)
    db.record_audit("cli-migration", "admin", "token_create_migration", name, "ok", "localhost", {"scopes": scopes, "allowed_slugs": slugs, "token_id": meta["id"]})
    # Raw token is intentionally printed once to stdout so the operator can copy it into the client's env/secret store.
    print(json.dumps({"token": raw, "meta": meta}, indent=2))
    print("IMPORTANTE: salva il token ora; non verrà più mostrato. Imposta MI9_API_KEY nel client e verifica prima di disabilitare la chiave bootstrap.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
