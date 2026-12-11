"""Calendar events CLI (#282).

    uv run python -m app.calendar_events sync [--kinds earnings,fomc,boj,bi_rdg]
        [--index JCI] [--symbols BBCA,BBRI] [--max-age-days 7]

``sync`` stores central-bank meeting dates (Fed and BoJ pages, BI's published list) and Yahoo
earnings dates. Exit codes: 0 ok; 1 everything failed; 2 some failed. A ticker Yahoo has
no earnings dates for counts as no_data, not as a failure (#297).
"""

from __future__ import annotations

import argparse
import logging
from typing import Optional, Sequence

KINDS = ("earnings", "fomc", "boj", "bi_rdg")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.calendar_events", description="StockHub calendar events"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sync = sub.add_parser("sync", help="download and store calendar events")
    sync.add_argument("--kinds", default=",".join(KINDS), help="comma-separated event kinds")
    sync.add_argument("--index", dest="index_code", help="index code for earnings, e.g. JCI")
    sync.add_argument("--symbols", default="", help="comma-separated symbols for earnings")
    sync.add_argument(
        "--max-age-days",
        type=int,
        default=7,
        help="skip tickers whose earnings were refreshed within N days (0 = refresh all)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    unknown = [k for k in kinds if k not in KINDS]
    if unknown:
        print(f"unknown kinds: {', '.join(unknown)}; known: {', '.join(KINDS)}")
        return 1

    from app.actions.service import select_tickers
    from app.calendar_events.service import SyncResult, sync_central_banks, sync_earnings
    from app.db.database import SessionLocal

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    failed: list[str] = []
    attempted = succeeded = 0
    with SessionLocal() as db:
        banks = [k for k in kinds if k != "earnings"]
        if banks:
            res = sync_central_banks(db, kinds=banks)
            print(
                f"central banks: synced={res.synced} added={res.added} superseded={res.superseded}"
            )
            attempted += len(banks)
            succeeded += res.synced
            failed += res.failed
        if "earnings" in kinds:
            tickers = select_tickers(db, args.index_code, symbols)
            earn: SyncResult = sync_earnings(db, tickers, max_age_days=args.max_age_days)
            print(
                f"earnings: tickers={len(tickers)} synced={earn.synced} skipped={earn.skipped} "
                f"no_data={earn.no_data} added={earn.added} superseded={earn.superseded} "
                f"failed={len(earn.failed)}"
            )
            attempted += len(tickers) - earn.skipped
            succeeded += earn.synced + earn.no_data
            failed += earn.failed
    for line in failed:
        print(f"failed {line}")
    if attempted and succeeded == 0:
        return 1
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
