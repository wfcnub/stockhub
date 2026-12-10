"""Macro series CLI (#143).

    uv run python -m app.macro sync                      # all active series
    uv run python -m app.macro sync --series USDIDR,VIX  # some series
    uv run python -m app.macro sync --start 2015-01-01 --full
    uv run python -m app.macro list                      # series, latest date, last error

Exit codes: 0 every series synced, 1 all failed, 2 some failed.
"""

from __future__ import annotations

import argparse
import logging
from datetime import date
from typing import Optional, Sequence


def _iso_date(value: str) -> str:
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from exc
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.macro", description="StockHub macro series"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sync = sub.add_parser("sync", help="download and store macro series")
    sync.add_argument("--series", help="comma-separated series codes (default: all active)")
    sync.add_argument("--start", type=_iso_date, help="start date when nothing is stored yet")
    sync.add_argument("--full", action="store_true", help="re-read from --start, not the window")
    sub.add_parser("list", help="print the series and their latest observation")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    from app.db.database import SessionLocal
    from app.macro.series import get_series
    from app.macro.service import MacroSyncService

    if args.command == "list":
        from app.routers.macro import series_summaries

        with SessionLocal() as db:
            for s in series_summaries(db):
                print(
                    f"{s['code']:<10} {s['source']:<6} {s['source_symbol']:<12} "
                    f"latest={s['latest_date'] or '-'} value={s['latest_value']} "
                    f"error={s['last_error'] or '-'}"
                )
        return 0

    codes = [c for c in (args.series or "").split(",") if c.strip()] or None
    if codes:
        try:
            for c in codes:
                get_series(c)
        except KeyError as exc:
            print(exc.args[0])
            return 1
    with SessionLocal() as db:
        results = MacroSyncService(db).sync_all(codes, start=args.start, full=args.full)
    failed = [r for r in results if r.error]
    for r in results:
        print(f"{r.code}: written={r.written} latest={r.latest_date} error={r.error or '-'}")
    if results and len(failed) == len(results):
        return 1
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
