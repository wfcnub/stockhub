"""Sync worker CLI.

    uv run python -m app.sync run --index JCI          # new job for an index (timer / compose)
    uv run python -m app.sync run --sync-id <id>       # run a pending job created by the API
    uv run python -m app.sync recover                  # mark abandoned jobs as failed
    uv run python -m app.sync init-index --index US_ETF  # create a known index row (#142)

Options for `run`: --start-date YYYY-MM-DD (first sync only), --workers N, --batch-size N,
--skip-ticker-list, --full (rewrite all indicator rows).

`init-index` exits 0 when the row was created or already matches its preset, 1 for an index
without a preset, 2 when an existing row differs from the preset (it is never changed).

Exit codes of `run`: 0 completed or cancelled, 1 failed, 2 completed with some ticker failures,
3 another sync for the index is already running.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from typing import Optional, Sequence


def _iso_date(value: str) -> str:
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from exc
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.sync", description="StockHub sync worker")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one sync job")
    target = run.add_mutually_exclusive_group(required=True)
    target.add_argument("--index", dest="index_code", help="index code, e.g. JCI")
    target.add_argument("--sync-id", help="run an existing pending job (created by the API)")
    run.add_argument("--start-date", type=_iso_date, help="first-sync start date (YYYY-MM-DD)")
    run.add_argument("--workers", type=int, default=None, help="parallel ticker downloads")
    run.add_argument(
        "--batch-size",
        type=int,
        default=None,
        help="tickers per batched price download (default YFINANCE_BATCH_SIZE; 1 = off)",
    )
    run.add_argument("--skip-ticker-list", action="store_true", help="don't refresh constituents")
    run.add_argument("--full", action="store_true", help="rewrite all indicator rows")
    run.add_argument(
        "--skip-signals",
        action="store_true",
        help="skip incremental signal detection and grading after sync",
    )

    sub.add_parser("recover", help="mark sync jobs without a live worker as failed")
    init = sub.add_parser(
        "init-index",
        help="create a known index row (JCI, SP500, NDX, US_ETF, STI, HSI, N225, KLCI) if missing",
    )
    init.add_argument("--index", dest="index_code", required=True, help="index code, e.g. US_ETF")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    from app.db.database import SessionLocal
    from app.sync.runner import recover_stale_jobs, run_job

    if args.command == "init-index":
        return _init_index(SessionLocal, args.index_code)

    if args.command == "recover":
        recovered = recover_stale_jobs(SessionLocal)
        print(f"recovered {len(recovered)} job(s): {', '.join(recovered) or '-'}")
        return 0

    recover_stale_jobs(SessionLocal)
    outcome = run_job(
        SessionLocal,
        index_code=args.index_code,
        sync_id=args.sync_id,
        start_date=args.start_date,
        workers=args.workers,
        skip_ticker_list=args.skip_ticker_list,
        full_recompute=args.full,
        batch_size=args.batch_size,
    )
    print(
        f"sync_id={outcome.sync_id} status={outcome.status} processed={outcome.processed}/"
        f"{outcome.total} failed={outcome.failed}"
        + (f" message={outcome.message}" if outcome.message else "")
    )
    if outcome.status == "completed" and not args.skip_signals:
        scanned = _run_post_sync_signals(
            SessionLocal, index_code=args.index_code, sync_id=outcome.sync_id
        )
        # Only after JCI's own sync and signal scan: a logged day is never rewritten.
        if scanned == "JCI":
            _run_post_sync_shadow(SessionLocal)
        _run_post_sync_alerts(SessionLocal)
    return outcome.exit_code


def _init_index(session_factory, code: str) -> int:
    from app.sync.index_presets import ensure_index

    try:
        with session_factory() as db:
            result = ensure_index(db, code)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if result.created:
        print(f"created index {result.code}")
        return 0
    if result.mismatches:
        print(
            f"index {result.code} exists but differs from its preset (not changed): "
            + "; ".join(result.mismatches),
            file=sys.stderr,
        )
        return 2
    print(f"index {result.code} exists")
    return 0


def _run_post_sync_signals(
    session_factory,
    *,
    index_code: Optional[str],
    sync_id: Optional[str],
) -> Optional[str]:
    """Run incremental signal scan + pending outcome grading. Never fails the sync.

    Returns the scanned index code (upper case), or ``None`` when the update failed.
    """
    logger = logging.getLogger(__name__)
    try:
        resolved_index = index_code
        if resolved_index is None and sync_id is not None:
            from sqlalchemy import select

            from app.models.index import Index
            from app.models.sync_job import SyncJob

            with session_factory() as db:
                resolved_index = db.execute(
                    select(Index.code)
                    .join(SyncJob, SyncJob.index_id == Index.id)
                    .where(SyncJob.sync_id == sync_id)
                ).scalar_one_or_none()

        from app.signals.pipeline import run_incremental_signal_update

        summary = run_incremental_signal_update(session_factory, index_code=resolved_index)
        logger.info(
            "Post-sync signals (%s): tickers=%d backfilled=%d waiting=%d events_inserted=%d "
            "outcomes_resolved=%d bucket_rows=%d elapsed=%.2fs",
            resolved_index or "ALL",
            summary.tickers_processed,
            summary.tickers_backfilled,
            summary.tickers_waiting,
            summary.events_inserted,
            summary.outcomes_resolved,
            summary.bucket_rows_rebuilt,
            summary.elapsed_seconds,
        )
    except Exception:
        logger.exception("Post-sync signal update failed (sync job itself succeeded)")
        return None
    return resolved_index.upper() if resolved_index else None


def _run_post_sync_shadow(session_factory) -> None:
    """Write today's hidden score_v2 rows for JCI (#342). Never fails the sync."""
    logger = logging.getLogger(__name__)
    try:
        from app.evaluation.score_v2_shadow import log_shadow_scores

        with session_factory() as db:
            log_shadow_scores(db)
    except Exception:
        logger.exception("score_v2 shadow log failed (sync job itself succeeded)")


def _run_post_sync_alerts(session_factory) -> None:
    """Queue fresh signal alerts and make one budgeted webhook pass. Never fails the sync.

    Not run by `app.signals backfill`: backfills only produce historical signals.
    """
    logger = logging.getLogger(__name__)
    try:
        from app.alerts.delivery import run_post_sync_delivery

        s = run_post_sync_delivery(session_factory)
        if s.enqueued or s.attempted:
            logger.info(
                "Post-sync alerts: enqueued=%d attempted=%d delivered=%d retry=%d failed=%d "
                "skipped_budget=%d",
                s.enqueued,
                s.attempted,
                s.delivered,
                s.retry_scheduled,
                s.failed_permanently,
                s.skipped_budget,
            )
    except Exception:
        logger.exception("Post-sync alert delivery failed (sync job itself succeeded)")


if __name__ == "__main__":
    sys.exit(main())
