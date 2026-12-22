"""CLI for signal history backfill, incremental update, and bucket stats rebuild (#132).

uv run python -m app.signals backfill --index JCI --chunk-size 25
uv run python -m app.signals update --index JCI
uv run python -m app.signals rebuild-stats
uv run python -m app.signals walkforward --index JCI --out-json wf.json --out-md wf.md
uv run python -m app.signals assign-tiers
uv run python -m app.signals tier-breakdown --detectors triangle,divergence --horizon 20 --index JCI
uv run python -m app.signals fix-late-dates [--index SP500] [--approved ids.csv [--write]]
uv run python -m app.signals restore-late-dates [--run 1] [--write]
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence


def _csv_list(value: str | None) -> list[str] | None:
    if not value:
        return None
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.signals",
        description="StockHub signal history backfill, incremental update, and stats CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    bf = sub.add_parser("backfill", help="stream full history and persist events + outcomes")
    bf.add_argument("--index", dest="index_code", default=None, help="index code, e.g. JCI")
    bf.add_argument("--symbols", default=None, help="comma-separated symbols, e.g. BBCA,BBRI")
    bf.add_argument("--detectors", default=None, help="comma-separated detector ids")
    bf.add_argument("--chunk-size", type=int, default=25, help="tickers per DB commit")
    bf.add_argument(
        "--workers", type=int, default=1, help="worker processes for the scan (default 1)"
    )
    bf.add_argument("--active-only", action="store_true", help="skip inactive/suspended tickers")
    bf.add_argument("--no-stats", action="store_true", help="skip signal_bucket_stats rebuild")
    bf.add_argument("--seed", type=int, default=42, help="bootstrap RNG seed")

    upd = sub.add_parser("update", help="incremental trailing-window scan + pending outcome grade")
    upd.add_argument("--index", dest="index_code", default=None, help="index code, e.g. JCI")
    upd.add_argument("--symbols", default=None, help="comma-separated symbols")
    upd.add_argument("--detectors", default=None, help="comma-separated detector ids")
    upd.add_argument("--extra-bars", type=int, default=10, help="trailing bars to scan for events")
    upd.add_argument("--chunk-size", type=int, default=25, help="tickers per DB commit")
    upd.add_argument("--no-stats", action="store_true", help="skip signal_bucket_stats rebuild")
    upd.add_argument("--seed", type=int, default=42, help="bootstrap RNG seed")

    stats = sub.add_parser("rebuild-stats", help="rebuild signal_bucket_stats from stored outcomes")
    stats.add_argument("--detectors", default=None, help="comma-separated detector ids")
    stats.add_argument("--seed", type=int, default=42, help="bootstrap RNG seed")

    wf = sub.add_parser(
        "walkforward", help="pre-registered dev/test evaluation of divergence v1.1.0 (#187)"
    )
    wf.add_argument("--index", dest="index_code", default="JCI", help="index code, e.g. JCI")
    wf.add_argument("--symbols", default=None, help="comma-separated symbols")
    wf.add_argument("--dev-end", default="2023-12-31", help="last dev signal date (ISO)")
    wf.add_argument("--test-start", default="2024-01-01", help="first test signal date (ISO)")
    wf.add_argument("--bootstrap", type=int, default=1000, help="bootstrap resamples")
    wf.add_argument("--min-dev-n", type=int, default=300, help="min dev n for selection")
    wf.add_argument("--seed", type=int, default=42, help="bootstrap RNG seed")
    wf.add_argument("--out-json", default=None, help="write the full report as JSON")
    wf.add_argument("--out-md", default=None, help="write the Markdown summary")

    sub.add_parser(
        "assign-tiers", help="freeze liquidity/market-cap tiers on untiered events (#189)"
    )

    tb = sub.add_parser(
        "tier-breakdown", help="Markdown outcome breakdown by liquidity/market-cap tier (#189)"
    )
    tb.add_argument("--detectors", default="triangle,divergence", help="comma-separated ids")
    tb.add_argument("--horizon", type=int, default=20, help="grading horizon in bars")
    tb.add_argument("--index", dest="index_code", default=None, help="index code, e.g. JCI")
    tb.add_argument("--bootstrap", type=int, default=1000, help="bootstrap resamples")
    tb.add_argument("--seed", type=int, default=42, help="bootstrap RNG seed")

    fld = sub.add_parser(
        "fix-late-dates",
        help="correct late-dated signals in place (#371, dry run by default)",
    )
    fld.add_argument("--index", dest="index_code", default=None, help="index code, e.g. SP500")
    fld.add_argument("--symbols", default=None, help="comma-separated symbols")
    fld.add_argument(
        "--write",
        action="store_true",
        help="persist updates (dry run if omitted); needs --approved",
    )
    fld.add_argument(
        "--approved",
        default=None,
        help="CSV with an 'id' column: only these ids may be written (#381)",
    )
    fld.add_argument("--workers", type=int, default=2, help="worker processes (default 2)")
    fld.add_argument("--out-csv", default=None, help="optional CSV path for the late-date list")

    rld = sub.add_parser(
        "restore-late-dates",
        help="put back the rows one fix-late-dates --write changed (#381, dry run by default)",
    )
    rld.add_argument("--run", type=int, default=None, help="run number (default: the newest)")
    rld.add_argument("--write", action="store_true", help="persist the restore")

    return parser


def _run_walkforward(args: argparse.Namespace) -> int:
    import json
    from datetime import date
    from pathlib import Path

    from app.db.database import SessionLocal
    from app.detectors.loader import stream_ticker_bars
    from app.evaluation.walkforward import (
        WalkForwardConfig,
        collect_signals,
        evaluate,
        render_markdown,
    )

    cfg = WalkForwardConfig(
        dev_end=date.fromisoformat(args.dev_end),
        test_start=date.fromisoformat(args.test_start),
        n_bootstrap=args.bootstrap,
        min_dev_n=args.min_dev_n,
        seed=args.seed,
    )
    with SessionLocal() as db:
        batches = stream_ticker_bars(
            db,
            index_code=args.index_code,
            symbols=_csv_list(args.symbols),
            active_only=False,
            required_inputs={"ohlcv", "rsi_14"},
            read_only=True,
        )
        collected = collect_signals(batches, cfg)
    report = evaluate(collected, cfg)
    markdown = render_markdown(report)
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, indent=2, default=str))
    if args.out_md:
        Path(args.out_md).write_text(markdown)
    if not args.out_json and not args.out_md:
        print(markdown)
    sel = report["selected"]
    print(
        f"walkforward dev={report['universe']['dev_signals']} "
        f"test={report['universe']['test_signals']} "
        f"selected={sel['label'] if sel else 'none'} "
        f"recommend={report['decision']['recommend_v1_1_0_as_default']}"
    )
    return 0


def _run_fix_late_dates(args: argparse.Namespace) -> int:
    """Exit codes: 0 ok; 1 refused, nothing written."""
    from pathlib import Path

    from app.db.database import SessionLocal
    from app.signals.late_dates import (
        ApprovedListError,
        fix_late_dates,
        read_approved_ids,
        write_candidates_csv,
    )

    if args.write and not args.approved:
        print(
            "refused: --write needs --approved FILE, the approved list as a CSV with an 'id' "
            "column; nothing written",
            file=sys.stderr,
        )
        return 1
    try:
        approved = read_approved_ids(Path(args.approved)) if args.approved else None
    except ApprovedListError as exc:
        print(f"refused: {exc}; nothing written", file=sys.stderr)
        return 1

    summary = fix_late_dates(
        SessionLocal,
        index_code=args.index_code,
        symbols=_csv_list(args.symbols),
        write=args.write,
        approved_ids=approved,
        workers=args.workers,
    )
    if args.out_csv:
        write_candidates_csv(Path(args.out_csv), summary.candidates)
    mode = "DRY RUN" if summary.dry_run else "APPLIED"
    print(
        f"fix-late-dates ({mode}) tickers={summary.tickers_scanned} "
        f"checked={summary.events_checked} late={summary.late_found} "
        f"missing_from_full={summary.missing_from_full_scan} "
        f"idx_late={summary.idx_late_count} idx_blocked={summary.idx_blocked} "
        f"idx_min_bars={summary.idx_min_bars_after} "
        f"eligible={summary.eligible_count} "
        f"not_approved={len(summary.not_approved)} "
        f"approved_not_late={len(summary.approved_not_late)} "
        f"events_updated={summary.events_updated} "
        f"outcomes_updated={summary.outcomes_updated} "
        f"outcomes_inserted={summary.outcomes_inserted} "
        f"run={summary.run_id} "
        f"bucket_rows={summary.bucket_rows_rebuilt} "
        f"elapsed={summary.elapsed_seconds:.2f}s"
    )
    for c in summary.not_approved:
        print(
            f"not approved, not written: {c.event_id} {c.symbol} {c.market} {c.detector_id} "
            f"{c.old_date} -> {c.new_date}"
        )
    if summary.approved_not_late:
        ids = ",".join(str(i) for i in summary.approved_not_late)
        print(f"approved, but not late in this scan: {ids}")
    return 0


def _run_restore_late_dates(args: argparse.Namespace) -> int:
    """Exit codes: 0 ok; 1 refused; 2 some rows changed since and were skipped."""
    from app.db.database import SessionLocal
    from app.rescale.repair import RepairError
    from app.signals.late_date_restore import RestoreError, restore_late_dates

    try:
        summary = restore_late_dates(SessionLocal, run_id=args.run, write=args.write)
    except (RestoreError, RepairError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    mode = "DRY RUN" if summary.dry_run else "APPLIED"
    markets = ",".join(f"{m}:{n}" for m, n in sorted(summary.by_market.items()))
    print(
        f"restore-late-dates ({mode}) run={summary.run_id} "
        f"fixed_at={summary.fixed_at.isoformat()} logged={summary.logged} "
        f"events_restored={summary.events_restored} by_market={markets or 'none'} "
        f"outcomes_restored={summary.outcomes_restored} "
        f"outcomes_regraded={summary.outcomes_regraded} "
        f"outcomes_removed={summary.outcomes_removed} "
        f"skipped={len(summary.skipped)} "
        f"bucket_rows={summary.bucket_rows_rebuilt}"
    )
    for line in summary.skipped:
        print(f"skipped: {line}")
    return 2 if summary.skipped else 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    if args.command == "walkforward":
        return _run_walkforward(args)

    if args.command == "fix-late-dates":
        return _run_fix_late_dates(args)

    if args.command == "restore-late-dates":
        return _run_restore_late_dates(args)

    if args.command in ("assign-tiers", "tier-breakdown"):
        from app.db.database import SessionLocal as _Session
        from app.signals.tiers import assign_event_tiers, tier_breakdown

        with _Session() as db:
            if args.command == "assign-tiers":
                n = assign_event_tiers(db)
                db.commit()
                print(f"assign-tiers events={n}")
                return 0
            print(
                tier_breakdown(
                    db,
                    detector_ids=_csv_list(args.detectors) or [],
                    horizon=args.horizon,
                    index_code=args.index_code,
                    n_bootstrap=args.bootstrap,
                    seed=args.seed,
                )
            )
        return 0

    from app.db.database import SessionLocal
    from app.signals.pipeline import backfill_signals, run_incremental_signal_update
    from app.signals.stats import rebuild_bucket_stats

    if args.command == "backfill":
        summary = backfill_signals(
            SessionLocal,
            index_code=args.index_code,
            symbols=_csv_list(args.symbols),
            detector_ids=_csv_list(args.detectors),
            active_only=args.active_only,
            chunk_size=args.chunk_size,
            workers=args.workers,
            rebuild_stats=not args.no_stats,
            seed=args.seed,
        )
        print(
            f"backfill tickers={summary.tickers_processed} "
            f"events_inserted={summary.events_inserted} "
            f"outcomes_inserted={summary.outcomes_inserted} "
            f"outcomes_resolved={summary.outcomes_resolved} "
            f"bucket_rows={summary.bucket_rows_rebuilt} "
            f"elapsed={summary.elapsed_seconds:.2f}s"
        )
        return 0

    if args.command == "update":
        summary = run_incremental_signal_update(
            SessionLocal,
            index_code=args.index_code,
            symbols=_csv_list(args.symbols),
            detector_ids=_csv_list(args.detectors),
            extra_bars=args.extra_bars,
            chunk_size=args.chunk_size,
            rebuild_stats=not args.no_stats,
            seed=args.seed,
        )
        print(
            f"update tickers={summary.tickers_processed} "
            f"backfilled={summary.tickers_backfilled} waiting={summary.tickers_waiting} "
            f"events_inserted={summary.events_inserted} "
            f"outcomes_inserted={summary.outcomes_inserted} "
            f"outcomes_resolved={summary.outcomes_resolved} "
            f"bucket_rows={summary.bucket_rows_rebuilt} "
            f"elapsed={summary.elapsed_seconds:.2f}s"
        )
        return 0

    with SessionLocal() as db:
        rows = rebuild_bucket_stats(
            db,
            detector_ids=_csv_list(args.detectors),
            seed=args.seed,
        )
    print(f"rebuild-stats bucket_rows={rows}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
