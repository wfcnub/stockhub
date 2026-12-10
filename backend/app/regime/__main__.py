"""``python -m app.regime compute|validate`` (#144).

compute   classify the full history of each index and store it (needs the index macro series)
validate  print the sign-off report as JSON; exit 1 when a distribution or flip gate fails
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date

from app.db.database import SessionLocal
from app.regime.classifier import CURRENT_VERSION
from app.regime.service import INDEX_SERIES, RegimeError, compute, validate

logger = logging.getLogger("app.regime")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.regime")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compute", help="classify and store regimes")
    c.add_argument(
        "--index",
        dest="index_codes",
        action="append",
        help=f"index code (repeatable); default {sorted(INDEX_SERIES)}",
    )
    c.add_argument("--version", default=CURRENT_VERSION)
    v = sub.add_parser("validate", help="print the sign-off report")
    v.add_argument("--index", dest="index_code", default="JCI")
    v.add_argument("--version", default=CURRENT_VERSION)
    v.add_argument("--since", type=date.fromisoformat, default=date(2015, 1, 1))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    with SessionLocal() as db:
        if args.cmd == "compute":
            failed = 0
            for code in args.index_codes or sorted(INDEX_SERIES):
                try:
                    days = compute(db, code, args.version)
                except RegimeError as exc:
                    logger.warning("%s: %s", code, exc)
                    failed += 1
                    continue
                last = next((d for d in reversed(days) if d.state), None)
                logger.info(
                    "%s: %d days, latest %s",
                    code,
                    len(days),
                    f"{last.date} {last.state}" if last else "none",
                )
            return 1 if failed else 0
        try:
            report = validate(db, args.index_code, args.version, args.since)
        except RegimeError as exc:
            logger.error("%s", exc)
            return 2
        json.dump(report, sys.stdout, indent=2, default=str)
        sys.stdout.write("\n")
        return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
