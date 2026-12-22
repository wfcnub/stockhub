"""Data-health CLI (#193).

    python -m app.health check  [--index JCI] [--format json|kv] [--strict]
    python -m app.health latest [--index JCI] [--format json|kv] [--strict]

``check`` is the post-sync run: it prunes ``price_revisions`` older than
``DATA_HEALTH_RETENTION_DAYS``, clears the undo data of dividend rewrites older than
``DIVIDEND_SNAPSHOT_RETENTION_DAYS`` (#380) and then runs the checks. ``latest`` only runs the
checks (read-only, the same result as ``GET /api/v1/health/data``).

``--format kv`` prints one log line, e.g.
``status=warn index=JCI stale_bars=warn:3 missing_sessions=ok:0 ...``.

Exit codes: 0 done (whatever the status), 3 unknown index. With ``--strict``: 1 when the
status is ``fail``, 2 when it is ``warn``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from sqlalchemy import select

from app.db.database import SessionLocal
from app.health.checks import prune_revisions, run_data_checks
from app.models import Index
from app.rescale.service import clear_old_snapshots

EXIT_UNKNOWN_INDEX = 3
STRICT_EXIT = {"ok": 0, "warn": 2, "fail": 1}


def format_kv(result: dict, pruned: int | None = None, cleared: int | None = None) -> str:
    parts = [f"status={result['status']}", f"index={result['index'] or 'ALL'}"]
    parts += [f"{c['id']}={c['status']}:{c['count']}" for c in result["checks"]]
    if pruned is not None:
        parts.append(f"pruned_revisions={pruned}")
    if cleared is not None:
        parts.append(f"cleared_rewrite_snapshots={cleared}")
    last = result["last_run_at"]
    parts.append(f"last_run_at={last.isoformat() if last else 'none'}")
    return " ".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.health", description=__doc__)
    parser.add_argument("command", choices=("check", "latest"))
    parser.add_argument("--index", help="index code, e.g. JCI (default: all active indexes)")
    parser.add_argument("--format", choices=("json", "kv"), default="json")
    parser.add_argument("--strict", action="store_true", help="non-zero exit on warn or fail")
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        index = None
        if args.index:
            index = db.scalar(select(Index).where(Index.code == args.index.strip().upper()))
            if index is None:
                print(f"unknown index: {args.index}", file=sys.stderr)
                return EXIT_UNKNOWN_INDEX
        pruned = prune_revisions(db) if args.command == "check" else None
        cleared = clear_old_snapshots(db) if args.command == "check" else None
        result = run_data_checks(db, index)

    if args.format == "kv":
        print(format_kv(result, pruned, cleared))
    else:
        body = dict(result)
        if pruned is not None:
            body["pruned_revisions"] = pruned
        if cleared is not None:
            body["cleared_rewrite_snapshots"] = cleared
        print(json.dumps(body, default=str, indent=2))
    return STRICT_EXIT[result["status"]] if args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
