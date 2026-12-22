"""Dividend price rewrite CLI (#372).

    uv run python -m app.rescale repair [--index JCI] [--symbols DPZ] [--compare-signals]
    uv run python -m app.rescale repair --write [--max-tickers 60]
    uv run python -m app.signals rebuild-stats  # once after repair --write
    uv run python -m app.rescale log [--index JCI]
    uv run python -m app.rescale undo 12
    uv run python -m app.rescale early-signals [--index SP500]

``early-signals`` counts, by market and detector, the signals a scan created after an ex-date bar
was stored but before the older bars were rescaled (#381). It is read-only.
``undo`` works for ``DIVIDEND_SNAPSHOT_RETENTION_DAYS`` (default 90) after the rewrite; then
``python -m app.health check`` clears the saved values and ``log`` shows ``can_undo`` no (#380).
``repair`` is a dry run unless ``--write`` is given. Output is counts only. Exit codes: 0 ok;
1 refused or unknown; 2 some tickers have a problem and were not changed.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.rescale", description="StockHub dividend price rewrite"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    repair = sub.add_parser("repair", help="apply missed dividend factors (dry run by default)")
    repair.add_argument("--index", dest="index_code", help="index code, e.g. JCI")
    repair.add_argument("--symbols", default="", help="comma-separated symbols")
    repair.add_argument("--write", action="store_true", help="store the changes")
    repair.add_argument("--include-undone", action="store_true", help="redo reversed rewrites")
    repair.add_argument(
        "--compare-signals",
        action="store_true",
        help="count per detector the signals a full scan would remove or add",
    )
    repair.add_argument("--workers", type=int, help="processes (default DIVIDEND_REPAIR_WORKERS)")
    repair.add_argument("--max-tickers", type=int, help="override the ticker limit")
    log = sub.add_parser("log", help="list applied rewrites")
    log.add_argument("--index", dest="index_code", help="index code, e.g. JCI")
    early = sub.add_parser(
        "early-signals",
        help="count signals created between an ex-date bar and its rewrite (read-only)",
    )
    early.add_argument("--index", dest="index_code", help="index code, e.g. SP500")
    undo = sub.add_parser("undo", help="reverse one log row")
    undo.add_argument("log_id", type=int)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from sqlalchemy import select
    from sqlalchemy.orm import defer

    from app.db.database import SessionLocal
    from app.models import Index, Ticker, in_index
    from app.models.price_rescale import PriceRescale
    from app.rescale import repair
    from app.rescale.service import early_signal_counts

    try:
        if args.command == "undo":
            row = repair.run_undo(SessionLocal, args.log_id)
            print(f"undone: log {row.id}, ex-date {row.ex_date}, {row.row_count} bars")
            return 0
        if args.command == "early-signals":
            with SessionLocal() as db:
                counts = early_signal_counts(db, args.index_code)
            print("market detector signals")
            for market, detector, n in counts:
                print(market, detector, n)
            print(f"total: {sum(n for _, _, n in counts)}")
            return 0
        if args.command == "log":
            with SessionLocal() as db:
                query = (
                    select(PriceRescale, Ticker.symbol, PriceRescale.snapshot.has_key("prices"))
                    .options(defer(PriceRescale.snapshot))
                    .join(Ticker, Ticker.id == PriceRescale.ticker_id)
                    .order_by(PriceRescale.id)
                )
                if args.index_code:
                    index = db.scalar(select(Index).where(Index.code == args.index_code.upper()))
                    if index is None:
                        raise repair.RepairError(f"index {args.index_code} not found")
                    query = query.where(in_index(index.id, active_only=False))
                print(
                    "id ticker ex_date first_date last_date bars signals outcomes source undone "
                    "can_undo"
                )
                for row, symbol, has_snapshot in db.execute(query).all():
                    print(
                        row.id,
                        symbol,
                        row.ex_date,
                        row.first_date,
                        row.last_date,
                        row.row_count,
                        row.signal_count,
                        row.outcome_count,
                        row.source,
                        "yes" if row.undone_at else "no",
                        "yes" if has_snapshot and not row.undone_at else "no",
                    )
            return 0
        results = repair.run_repair(
            SessionLocal,
            index_code=args.index_code,
            symbols=[s for s in args.symbols.split(",") if s.strip()],
            options=repair.Options(
                write=args.write,
                include_undone=args.include_undone,
                compare_signals=args.compare_signals,
            ),
            workers=args.workers,
            max_tickers=args.max_tickers,
        )
    except (repair.RepairError, RuntimeError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(format_results(results, write=args.write))
    return 2 if any(r.problem for r in results) else 0


def format_results(results, *, write: bool) -> str:
    lines = [] if write else ["DRY RUN: nothing was stored. Use --write to apply."]
    lines.append("ticker dividends bars signals regraded pending")
    changed = [r for r in results if r.rescales]
    for r in changed:
        lines.append(
            f"{r.symbol} {r.rescales} {r.bars} {r.signals} {r.outcomes} {r.pending_outcomes}"
        )
        for detector, (removed, added) in sorted(r.scan_diff.items()):
            lines.append(f"  full scan {detector}: remove {removed}, add {added}")
    lines.append(
        f"total: {len(results)} checked, {len(changed)} rewritten, "
        f"{sum(r.bars for r in changed)} bars, {sum(r.signals for r in changed)} signals, "
        f"{sum(r.outcomes for r in changed)} outcomes regraded, "
        f"{sum(r.pending_outcomes for r in changed)} pending"
    )
    lines.extend(f"not changed: {r.symbol}: {r.problem}" for r in results if r.problem)
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
