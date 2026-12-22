"""Corporate actions CLI (#192).

    uv run python -m app.actions sync [--index JCI] [--symbols BBCA,BBRI]
    uv run python -m app.actions check [--index JCI] [--symbols BBCA]

``sync`` stores Yahoo dividends and splits. ``check`` lists stored splits inside each ticker's
stored price history and whether the bars around and shortly before the ex-date are on one scale
(``step=`` is the first bar after a jump by the ratio); it never rewrites prices. Exit codes:
0 ok; 1 every ticker failed (sync); 2 some failed (sync) or at least one split is unadjusted
(check).
"""

from __future__ import annotations

import argparse
import logging
from typing import Optional, Sequence


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.actions", description="StockHub corporate actions"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("sync", "download and store dividends and splits"),
        ("check", "find stored splits whose price history is not adjusted"),
    ):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--index", dest="index_code", help="index code, e.g. JCI")
        cmd.add_argument("--symbols", default="", help="comma-separated symbols")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    from app.actions.service import UNADJUSTED, select_tickers, split_checks, sync_actions
    from app.db.database import SessionLocal

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    with SessionLocal() as db:
        tickers = select_tickers(db, args.index_code, symbols)
        if args.command == "sync":
            result = sync_actions(db, tickers)
            failed = result.failed or []
            print(f"tickers={result.tickers} new_actions={result.new_actions} failed={len(failed)}")
            for line in failed:
                print(f"failed {line}")
            if tickers and len(failed) == len(tickers):
                return 1
            return 2 if failed else 0

        checks = split_checks(db, tickers)
        for c in checks:
            step = f" step={c.step_date}" if c.step_date else ""
            print(
                f"{c.symbol:<8} {c.ex_date} ratio={c.ratio:g} prev_close={c.prev_close:g} "
                f"close={c.close:g} {c.status}{step}"
            )
        bad = sum(1 for c in checks if c.status == UNADJUSTED)
        print(f"splits={len(checks)} unadjusted={bad}")
        return 2 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
