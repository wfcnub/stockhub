"""One-time repair and undo for dividend price steps (#372).

The list of tickers is built on the day it runs, by comparing every stored bar with a fresh
download, so steps that left no revision are found too. A dry run does the full work in a
transaction that is rolled back.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.detectors import list_detectors, stream_ticker_bars
from app.models import Index, IndexTicker, Ticker, in_index
from app.models.price_rescale import PriceRescale
from app.models.signal import SignalEvent
from app.rescale.core import solve
from app.rescale.service import (
    FetchActions,
    apply_rescales,
    clear_reports,
    fetched_closes,
    logged_ex_dates,
    record_report,
    regrade,
    stored_closes,
    undo,
)
from app.services.data_sync import DataSyncService, FetchBars
from app.sync.market_time import drop_unfinished_bars, local_today, now_wib
from app.sync.price_corrections import apply_price_corrections
from app.sync.runner import IndexLock
from app.tools.yfinance import download_stock_data, fetch_actions

logger = logging.getLogger(__name__)

# Tickers one repair may rewrite, over all selected markets, unless --max-tickers is given.
DEFAULT_MAX_TICKERS = 50


class RepairError(RuntimeError):
    """The command cannot run; nothing was written."""


@dataclass(frozen=True)
class Options:
    write: bool = False
    include_undone: bool = False
    compare_signals: bool = False


@dataclass
class TickerResult:
    symbol: str
    rescales: int = 0
    bars: int = 0
    signals: int = 0
    outcomes: int = 0
    pending_outcomes: int = 0
    # detector_id -> (stored signals a full scan would remove, signals it would add)
    scan_diff: dict[str, tuple[int, int]] = field(default_factory=dict)
    problem: str | None = None


def select_tickers(
    db: Session, index_code: str | None = None, symbols: Sequence[str] = ()
) -> list[int]:
    query = select(Ticker.id).where(Ticker.is_active.is_(True)).order_by(Ticker.symbol)
    if index_code:
        index = db.scalar(select(Index).where(Index.code == index_code.upper()))
        if index is None:
            raise RepairError(f"index {index_code} not found")
        query = query.where(in_index(index.id))
    if symbols:
        query = query.where(Ticker.symbol.in_([s.strip().upper() for s in symbols]))
    return list(db.scalars(query).all())


@contextmanager
def index_locks(session_factory: sessionmaker[Session], ticker_ids: Sequence[int]):
    """Hold the sync lock of every index these tickers are in, so no sync writes meanwhile."""
    engine = session_factory.kw["bind"]
    with session_factory() as db:
        index_ids = sorted(
            set(
                db.scalars(
                    select(IndexTicker.index_id).where(IndexTicker.ticker_id.in_(ticker_ids))
                ).all()
            )
        )
    held: list[IndexLock] = []
    try:
        for index_id in index_ids:
            lock = IndexLock(engine, index_id)
            if not lock.acquire():
                raise RepairError(f"a sync is running for index id {index_id}; try again later")
            held.append(lock)
        yield
    finally:
        for lock in held:
            lock.release()


def _scan_diff(db: Session, ticker: Ticker) -> dict[str, tuple[int, int]]:
    detectors = list_detectors()
    inputs = frozenset().union(*(d.required_inputs for d in detectors))
    stored: dict[tuple[str, str, str], set[str]] = {}
    for detector_id, version, params, key in db.execute(
        select(
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.params_hash,
            SignalEvent.dedup_key,
        ).where(SignalEvent.ticker_id == ticker.id)
    ).all():
        stored.setdefault((detector_id, version, params), set()).add(key)
    out: dict[str, tuple[int, int]] = {}
    for batch in stream_ticker_bars(
        db, symbols=[ticker.symbol], active_only=False, required_inputs=inputs
    ):
        if batch.ticker_id != ticker.id:
            continue
        for det in detectors:
            old = stored.get((det.id, det.version, det.params_hash()), set())
            new = (
                {s.dedup_key for s in det.scan(batch.bars)}
                if len(batch.bars) >= det.min_bars
                else set()
            )
            if old - new or new - old:
                out[det.id] = (len(old - new), len(new - old))
    return out


def repair_ticker(
    db: Session,
    ticker_id: int,
    options: Options,
    *,
    fetch_bars: FetchBars = download_stock_data,
    actions: FetchActions = fetch_actions,
    now: datetime | None = None,
) -> TickerResult:
    """Compare one ticker's whole history and rescale it; commits only when writing."""
    ticker = db.get(Ticker, ticker_id)
    assert ticker is not None
    result = TickerResult(ticker.symbol)
    try:
        stored = stored_closes(db, ticker_id)
        if not stored:
            return result
        now = now or now_wib()
        today = local_today(now, ticker.timezone)
        symbol, suffix = DataSyncService(db).fetch_target(ticker)
        known = actions(symbol, suffix)
        dividends = [(d, v) for d, kind, v in known if kind == "dividend" and d <= today]
        if not any(d > min(stored) for d, _ in dividends):
            return result
        df = fetch_bars(symbol, min(stored).isoformat(), f"{today.isoformat()} 23:59:59", suffix)
        if df is None or df.empty:
            result.problem = "no price data from the source"
            return result
        df = drop_unfinished_bars(
            df, now, exchange=ticker.exchange, asset_class=ticker.asset_class, tz=ticker.timezone
        )
        df, _ = apply_price_corrections(df, exchange=ticker.exchange, symbol=ticker.symbol)
        plan = solve(
            stored,
            fetched_closes(df),
            dividends,
            [d for d, kind, _ in known if kind == "split"],
            overlap_tolerance_bps=settings.DIVIDEND_OVERLAP_TOLERANCE_BPS,
            factor_tolerance_bps=settings.DIVIDEND_FACTOR_TOLERANCE_BPS,
            skip=logged_ex_dates(db, ticker_id, include_undone=not options.include_undone),
        )
        if plan.problem is not None:
            result.problem = f"{plan.problem.reason}: {plan.problem.detail}"
            record_report(db, ticker_id, plan.problem)
        elif plan.rescales:
            applied = apply_rescales(db, ticker_id, plan.rescales, source="repair")
            clear_reports(db, ticker_id)
            DataSyncService(db)._calculate_and_upsert_indicators(ticker_id)
            regrade(db, ticker, applied)
            result.rescales = len(applied)
            result.bars = max(a.log.row_count for a in applied)
            result.signals = len({s["id"] for a in applied for s in a.log.snapshot["signals"]})
            result.outcomes = len(
                {
                    (o["event_id"], o["horizon_bars"])
                    for a in applied
                    for o in a.log.snapshot["outcomes"]
                }
            )
            # The oldest ex-date's set is inside the newest one's: take the largest.
            result.pending_outcomes = max(a.pending_outcomes for a in applied)
            if options.compare_signals:
                result.scan_diff = _scan_diff(db, ticker)
        else:
            clear_reports(db, ticker_id)
        if options.write:
            db.commit()
        return result
    except Exception as exc:  # one ticker must not stop the others
        logger.warning("Repair failed for %s: %s: %s", result.symbol, type(exc).__name__, exc)
        return TickerResult(result.symbol, problem=f"{type(exc).__name__}: {exc}"[:300])
    finally:
        db.rollback()  # no-op after a commit


_WORKER_SESSION: sessionmaker[Session] | None = None


def _init_worker(url: str) -> None:
    global _WORKER_SESSION
    _WORKER_SESSION = sessionmaker(create_engine(url))


def _worker(ticker_id: int, options: Options, kwargs: dict) -> TickerResult:
    assert _WORKER_SESSION is not None
    with _WORKER_SESSION() as db:
        return repair_ticker(db, ticker_id, options, **kwargs)


def _run(
    session_factory: sessionmaker[Session],
    ticker_ids: Sequence[int],
    options: Options,
    workers: int,
    kwargs: dict,
) -> list[TickerResult]:
    if workers <= 1 or len(ticker_ids) <= 1:
        results = []
        for ticker_id in ticker_ids:
            with session_factory() as db:
                results.append(repair_ticker(db, ticker_id, options, **kwargs))
        return results
    url = session_factory.kw["bind"].url.render_as_string(hide_password=False)
    with ProcessPoolExecutor(workers, initializer=_init_worker, initargs=(url,)) as pool:
        futures = [pool.submit(_worker, t, options, kwargs) for t in ticker_ids]
        return [f.result() for f in futures]


def run_repair(
    session_factory: sessionmaker[Session],
    *,
    index_code: str | None = None,
    symbols: Sequence[str] = (),
    options: Options = Options(),
    workers: int | None = None,
    max_tickers: int | None = None,
    fetch_bars: FetchBars = download_stock_data,
    actions: FetchActions = fetch_actions,
    now: Callable[[], datetime] = now_wib,
) -> list[TickerResult]:
    """Repair the selected tickers. Without ``options.write`` nothing is stored."""
    workers = workers or settings.DIVIDEND_REPAIR_WORKERS
    limit = DEFAULT_MAX_TICKERS if max_tickers is None else max_tickers
    kwargs = {"fetch_bars": fetch_bars, "actions": actions, "now": now()}
    with session_factory() as db:
        ticker_ids = select_tickers(db, index_code, symbols)
    if not options.write:
        return _run(session_factory, ticker_ids, options, workers, kwargs)
    with index_locks(session_factory, ticker_ids):
        preview = _run(session_factory, ticker_ids, Options(), workers, kwargs)
        needed = sum(1 for r in preview if r.rescales)
        if needed > limit:
            raise RepairError(
                f"{needed} tickers need a rewrite, over the limit of {limit}; "
                "nothing written (see --max-tickers)"
            )
        return _run(session_factory, ticker_ids, options, workers, kwargs)


def run_undo(session_factory: sessionmaker[Session], log_id: int) -> PriceRescale:
    with session_factory() as db:
        row = db.get(PriceRescale, log_id)
        ticker_id = row.ticker_id if row else None
    if ticker_id is None:
        raise RepairError(f"no log row {log_id}")
    with index_locks(session_factory, [ticker_id]), session_factory() as db:
        log = undo(db, log_id)
        DataSyncService(db)._calculate_and_upsert_indicators(ticker_id)
        db.commit()
        db.refresh(log)
        db.expunge(log)
        return log
