"""Full signal history for a ticker that joins an index later (#374)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.alerts.delivery import enqueue_new_alerts
from app.config import settings
from app.evaluation.synthetic import generate_synthetic_dataset
from app.models import (
    DailyPrice,
    Index,
    SignalEvent,
    SignalOutcome,
    TechnicalIndicator,
    Ticker,
    WebhookDelivery,
    WebhookSubscription,
)
from app.services.data_sync import DataSyncService
from app.signals import pipeline
from app.signals.late_dates import fix_late_dates
from app.signals.pipeline import PipelineSummary, backfill_signals, run_incremental_signal_update
from tests.conftest import alembic_config

BARS = {s: list(b) for s, b in generate_synthetic_dataset(num_tickers=3, seed=42).items()}
OLD, NEW, NEW2 = sorted(BARS)

Signals = set[tuple[str, str, date]]


@pytest.fixture()
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True))
        db.commit()
    try:
        yield factory
    finally:
        engine.dispose()


def _add_bars(factory: sessionmaker[Session], symbol: str, start: int, end: int | None) -> None:
    with factory() as db:
        ticker = db.scalar(select(Ticker).where(Ticker.symbol == symbol))
        if ticker is None:
            index_id = db.scalars(select(Index.id)).one()
            ticker = Ticker(symbol=symbol, name=symbol, index_id=index_id, is_active=True)
            db.add(ticker)
            db.flush()
        for b in BARS[symbol][start:end]:
            db.add(
                DailyPrice(
                    ticker_id=ticker.id,
                    date=b.date,
                    open=b.close,
                    high=b.high,
                    low=b.low,
                    close=b.close,
                    volume=int(b.volume) if b.volume is not None else 100_000,
                )
            )
            if b.rsi is not None:
                db.add(
                    TechnicalIndicator(
                        ticker_id=ticker.id,
                        date=b.date,
                        indicator_type="rsi",
                        window_period=14,
                        value=b.rsi,
                    )
                )
        db.commit()


def _update(factory: sessionmaker[Session]) -> PipelineSummary:
    return run_incremental_signal_update(factory, index_code="JCI", n_bootstrap=20, seed=42)


def _signals(factory: sessionmaker[Session], symbol: str) -> Signals:
    with factory() as db:
        return {
            (d, k, day)
            for d, k, day in db.execute(
                select(SignalEvent.detector_id, SignalEvent.dedup_key, SignalEvent.signal_date)
                .join(Ticker, Ticker.id == SignalEvent.ticker_id)
                .where(Ticker.symbol == symbol)
            )
        }


def _marked(factory: sessionmaker[Session]) -> set[str]:
    with factory() as db:
        return set(
            db.scalars(select(Ticker.symbol).where(Ticker.signals_backfilled_at.isnot(None)))
        )


def _full_scan(factory: sessionmaker[Session], symbol: str) -> Signals:
    """What a full backfill stores for ``symbol``; replaces the stored signals."""
    with factory() as db:
        db.execute(text("DELETE FROM signal_events"))
        db.commit()
    backfill_signals(factory, symbols=[symbol], rebuild_stats=False)
    return _signals(factory, symbol)


def _late_end() -> int:
    """A length of NEW at which a first scan of only the last 10 bars dates a signal late."""
    from app.detectors import MarketBar, get_detector

    bars = [MarketBar.from_eval_bar(b) for b in BARS[NEW]]
    detector = get_detector("divergence")
    real = {s.dedup_key: s.signal_date for s in detector.scan(bars)}
    for end in range(120, len(bars)):
        for s in detector.scan(bars[:end], start_idx=end - 10):
            if s.signal_date > real[s.dedup_key]:
                return end
    raise AssertionError("no late-dated signal in the synthetic data")


def test_ticker_added_later_gets_real_dates_and_no_late_signal(
    factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    end = _late_end()
    _add_bars(factory, OLD, 0, end)
    backfill_signals(factory, index_code="JCI", n_bootstrap=20)
    before = _signals(factory, OLD)
    _add_bars(factory, NEW, 0, end)

    # Control: without the full scan this history does produce a late date.
    with monkeypatch.context() as m:
        m.setattr(pipeline, "_split_new_tickers", lambda *a, **k: ([], []))
        _update(factory)
    late = fix_late_dates(factory, workers=1)
    assert late.late_found > 0
    with factory() as db:
        new_id = db.scalar(select(Ticker.id).where(Ticker.symbol == NEW))
        db.execute(text("DELETE FROM signal_events WHERE ticker_id = :t"), {"t": new_id})
        db.commit()

    summary = _update(factory)
    assert (summary.tickers_backfilled, summary.tickers_waiting) == (1, 0)
    assert summary.events_inserted == len(_signals(factory, NEW)) > 0
    assert _signals(factory, OLD) == before
    assert fix_late_dates(factory, workers=1).late_found == 0

    # The next days use the short scan and still match a full scan.
    for day in range(end, end + 3):
        _add_bars(factory, NEW, day, day + 1)
        assert _update(factory).tickers_backfilled == 0
    stored = _signals(factory, NEW)
    assert stored == _full_scan(factory, NEW)


def test_full_scan_without_signals_is_done_only_once(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        ticker = Ticker(symbol="FLAT", index_id=db.scalars(select(Index.id)).one())
        db.add(ticker)
        db.flush()
        for i in range(120):
            db.add(
                DailyPrice(
                    ticker_id=ticker.id,
                    date=date(2026, 1, 1) + timedelta(days=i),
                    open=100,
                    high=100,
                    low=100,
                    close=100,
                    volume=0,
                )
            )
        db.add(Ticker(symbol="NOBARS", index_id=ticker.index_id))
        db.commit()

    first = _update(factory)
    assert (first.tickers_backfilled, first.events_inserted) == (1, 0)
    assert _marked(factory) == {"FLAT"}
    assert _update(factory).tickers_backfilled == 0


def test_tickers_over_the_limit_wait_without_a_short_scan(
    factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SIGNAL_BACKFILL_MAX_TICKERS", 1)
    _add_bars(factory, NEW, 0, 200)
    _add_bars(factory, NEW2, 0, 200)

    first = _update(factory)
    assert (first.tickers_backfilled, first.tickers_waiting) == (1, 1)
    assert _marked(factory) == {NEW}
    assert _signals(factory, NEW2) == set()

    second = _update(factory)
    assert (second.tickers_backfilled, second.tickers_waiting) == (1, 0)
    assert _marked(factory) == {NEW, NEW2}
    stored = _signals(factory, NEW2)
    assert stored == _full_scan(factory, NEW2)


def test_waiting_ticker_still_gets_pending_outcomes_graded(
    factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_bars(factory, NEW, 0, 150)
    _update(factory)
    with factory() as db:
        db.execute(text("UPDATE tickers SET signals_backfilled_at = NULL"))
        db.commit()
        pending = select(func.count()).where(SignalOutcome.status == "pending")
        before = db.scalar(pending)
        assert before
    events = _signals(factory, NEW)
    _add_bars(factory, NEW, 150, 230)
    monkeypatch.setattr(
        pipeline, "_split_new_tickers", lambda db, **k: ([], list(db.scalars(select(Ticker.id))))
    )
    assert _update(factory).outcomes_resolved > 0
    assert _signals(factory, NEW) == events


def test_new_listing_matches_a_full_scan_and_does_not_use_the_limit(
    factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Too few bars for every detector: full scan each day, marked once it has enough."""
    monkeypatch.setattr(settings, "SIGNAL_BACKFILL_MAX_TICKERS", 1)
    _add_bars(factory, OLD, 0, 200)
    _add_bars(factory, NEW, 0, 78)
    first = _update(factory)
    assert (first.tickers_backfilled, first.tickers_waiting) == (2, 0)
    assert _marked(factory) == {OLD}
    for day in range(78, 84):
        _add_bars(factory, NEW, day, day + 1)
        _update(factory)
    assert _marked(factory) == {OLD, NEW}
    stored = _signals(factory, NEW)
    assert stored == _full_scan(factory, NEW)


def test_backfill_marks_only_complete_scans(factory: sessionmaker[Session]) -> None:
    _add_bars(factory, NEW, 0, 200)
    backfill_signals(factory, index_code="JCI", detector_ids=["divergence"], rebuild_stats=False)
    assert _marked(factory) == set()
    backfill_signals(factory, index_code="JCI", rebuild_stats=False)
    assert _marked(factory) == {NEW}


def test_old_signals_of_a_new_ticker_send_no_alert(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        db.add(
            WebhookSubscription(
                name="all",
                url="https://example.com/hook",
                secret_ref="STOCKHUB_WEBHOOK_TEST",
                filters={"include_experimental": True, "include_backfill": True},
                cursor_event_id=0,
                active=True,
            )
        )
        db.commit()
    _add_bars(factory, NEW, 0, 200)
    assert _update(factory).events_inserted > 0
    with factory() as db:
        enqueue_new_alerts(db)
        oldest_fresh = BARS[NEW][198].date
        old = db.scalar(select(func.count()).where(SignalEvent.signal_date < oldest_fresh))
        sent = db.scalars(
            select(SignalEvent.signal_date).join(
                WebhookDelivery, WebhookDelivery.event_id == SignalEvent.id
            )
        ).all()
        assert old
        assert all(day >= oldest_fresh for day in sent)


@pytest.mark.parametrize(("days_away", "rescan"), [(40, True), (3, False)])
def test_ticker_that_returns_after_a_long_absence_is_scanned_again(
    factory: sessionmaker[Session], days_away: int, rescan: bool
) -> None:
    from app.sync.market_time import now_wib

    today = now_wib().date()
    with factory() as db:
        index = db.scalars(select(Index)).one()
        ticker = Ticker(symbol="BACK", index_id=index.id, signals_backfilled_at=now_wib())
        db.add(ticker)
        db.flush()
        db.add(
            DailyPrice(
                ticker_id=ticker.id,
                date=today - timedelta(days=days_away),
                open=1,
                high=1,
                low=1,
                close=1,
                volume=1,
            )
        )
        db.commit()
        for symbols in (["STAY"], ["STAY", "BACK"]):
            DataSyncService(
                db, fetch_ticker_list=lambda _code, s=symbols: s
            ).sync_index_ticker_list(index)
        db.refresh(ticker)
        assert ticker.is_active
        assert (ticker.signals_backfilled_at is None) is rescan


def test_migration_marks_tickers_that_had_a_full_scan(scratch_db_url: str) -> None:
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0020")
    engine = create_engine(scratch_db_url)
    try:
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO indexes (id, code, name) VALUES (1, 'JCI', 'IDX')"))
            conn.execute(
                text(
                    "INSERT INTO tickers (id, symbol, index_id) "
                    "VALUES (1, 'FULL', 1), (2, 'SHORT', 1), (3, 'NONE', 1)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO signal_events (ticker_id, detector_id, detector_version, "
                    "params_hash, dedup_key, signal_date, direction, sub_type, entry_price, "
                    "created_at) VALUES "
                    "(1, 'd', '1', 'p', 'a', '2024-05-01', 'bullish', 's', 1, '2026-12-09'), "
                    "(2, 'd', '1', 'p', 'a', '2026-11-25', 'bullish', 's', 1, '2026-12-09')"
                )
            )
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            marked = conn.scalars(
                text("SELECT symbol FROM tickers WHERE signals_backfilled_at IS NOT NULL")
            ).all()
        assert marked == ["FULL"]
    finally:
        engine.dispose()
