"""Stocks that leave an index or stop trading stay in the track records (#355)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import (
    DailyPrice,
    Index,
    IndexMembershipPeriod,
    SignalBucketStats,
    SignalEvent,
    SignalMarketRating,
    SignalOutcome,
    SignalProvisionalClose,
    Ticker,
)
from app.services.data_sync import DataSyncService
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.provisional import STOPPED_SESSIONS, stopped_tickers
from app.signals.stats import rebuild_bucket_stats
from tests.conftest import alembic_config

START = date(2026, 1, 5)


def _weekdays(n: int) -> list[date]:
    days: list[date] = []
    d = START
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


DAYS = _weekdays(120)


@pytest.fixture()
def db(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db: Session) -> Iterator[TestClient]:
    def _override():
        yield db

    app.dependency_overrides[get_db] = _override
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        app.dependency_overrides.pop(get_db, None)


def _index(db: Session, code: str = "JCI", **kwargs: Any) -> Index:
    index = Index(code=code, name=code, **kwargs)
    db.add(index)
    db.flush()
    return index


def _ticker(db: Session, index: Index, symbol: str, **kwargs: Any) -> Ticker:
    ticker = Ticker(symbol=symbol, name=symbol, index_id=index.id, **kwargs)
    db.add(ticker)
    db.flush()
    return ticker


def _bars(db: Session, ticker: Ticker, days: list[date], close: float, volume: int = 1000) -> None:
    db.add_all(
        DailyPrice(
            ticker_id=ticker.id,
            date=d,
            open=close,
            high=close,
            low=close,
            close=close,
            volume=volume,
        )
        for d in days
    )
    db.flush()


def _signal(
    db: Session,
    ticker: Ticker,
    day: date,
    *,
    status: str = "pending",
    exit_return_pct: float | None = None,
    direction: str = "bullish",
) -> SignalEvent:
    event = SignalEvent(
        ticker_id=ticker.id,
        detector_id="volatility_squeeze",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key=f"{ticker.symbol}-{day}-{direction}",
        signal_date=day,
        direction=direction,
        sub_type="release",
        entry_price=100.0,
        context={"strategy_type": "release"},
        bucket={"sub_type": "release"},
    )
    db.add(event)
    db.flush()
    db.add(
        SignalOutcome(
            event_id=event.id,
            horizon_bars=20,
            status=status,
            raw_return_pct=exit_return_pct,
            exit_return_pct=exit_return_pct,
            fee_bps=40.0,
        )
    )
    db.flush()
    return event


def _market(db: Session) -> tuple[Index, Ticker, Ticker]:
    """GONE trades 40 sessions at 90 and has one resolved and one open signal; STAY trades 80."""
    index = _index(db)
    gone = _ticker(db, index, "GONE")
    stay = _ticker(db, index, "STAY")
    _bars(db, gone, DAYS[:40], 90.0)
    _bars(db, stay, DAYS[:80], 100.0)
    _signal(db, gone, DAYS[5], status="hit", exit_return_pct=3.0)
    _signal(db, gone, DAYS[30])
    db.commit()
    return index, gone, stay


def _sync(db: Session, index: Index, symbols: list[str]) -> None:
    DataSyncService(db, fetch_ticker_list=lambda _code: symbols).sync_index_ticker_list(index)


def _rating(db: Session) -> SignalMarketRating:
    db.expire_all()
    return db.scalars(
        select(SignalMarketRating).where(SignalMarketRating.bucket_key == ALL_BUCKET_HASH)
    ).one()


def _legacy(db: Session) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Everything the legacy ratings read, without row ids and timestamps."""
    db.expire_all()
    stats = [
        tuple(
            getattr(row, c.name)
            for c in SignalBucketStats.__table__.columns
            if c.name not in {"id", "computed_at"}
        )
        for row in db.scalars(
            select(SignalBucketStats).order_by(
                SignalBucketStats.bucket_hash, SignalBucketStats.scope
            )
        )
    ]
    outcomes = db.execute(
        select(*SignalOutcome.__table__.columns).order_by(SignalOutcome.event_id)
    ).all()
    return stats, [tuple(row) for row in outcomes]


def _periods(db: Session, ticker: Ticker) -> list[IndexMembershipPeriod]:
    db.expire_all()
    return list(
        db.scalars(
            select(IndexMembershipPeriod)
            .where(IndexMembershipPeriod.ticker_id == ticker.id)
            .order_by(IndexMembershipPeriod.id)
        )
    )


def _count(db: Session, model: Any) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_removed_ticker_keeps_history_and_stays_in_statistics(db, client):
    index, gone, _ = _market(db)
    before = (_count(db, DailyPrice), _count(db, SignalEvent), _count(db, SignalOutcome))

    _sync(db, index, ["STAY"])
    rebuild_bucket_stats(db, n_bootstrap=50)

    assert db.get(Ticker, gone.id).is_active is False
    assert (_count(db, DailyPrice), _count(db, SignalEvent), _count(db, SignalOutcome)) == before
    [period] = _periods(db, gone)
    assert period.removed_at is not None
    assert period.removed_at_estimated is False

    stats = db.scalars(
        select(SignalBucketStats).where(
            SignalBucketStats.bucket_hash == ALL_BUCKET_HASH, SignalBucketStats.scope == "ALL"
        )
    ).one()
    assert (stats.n, stats.pending, stats.inactive_ticker_count) == (1, 1, 1)

    rating = _rating(db)
    assert rating.sample_count == 2  # the resolved signal and the provisional close
    assert rating.inactive_ticker_count == 1
    assert rating.provisional_close_count == 1
    close = db.scalars(select(SignalProvisionalClose)).one()
    assert (close.close_date, close.close_price, close.status) == (DAYS[39], 90.0, "miss")
    assert close.raw_return_pct == pytest.approx(-10.0)
    assert close.exit_return_pct == pytest.approx(-10.4)

    history = client.get("/api/v1/tickers/GONE/signals/history?include_pending=true").json()
    summary = history["similar_summary"]["volatility_squeeze"]
    assert summary["inactive_ticker_count"] == 1
    assert summary["market_inactive_ticker_count"] == 1
    assert summary["market_provisional_close_count"] == 1


def test_returning_ticker_keeps_both_membership_periods(db):
    index, gone, _ = _market(db)

    _sync(db, index, ["STAY"])
    _sync(db, index, ["STAY", "GONE"])

    first, second = _periods(db, gone)
    assert first.removed_at is not None
    assert second.removed_at is None
    assert second.joined_at >= first.removed_at

    _sync(db, index, ["STAY", "GONE"])  # an unchanged list adds nothing
    assert len(_periods(db, gone)) == 2


def test_provisional_close_leaves_legacy_ratings_unchanged_and_is_undone(db):
    _, gone, _ = _market(db)
    rebuild_bucket_stats(db, n_bootstrap=50)
    legacy_before = _legacy(db)
    assert _rating(db).sample_count == 1
    assert _rating(db).provisional_close_count == 0
    assert _rating(db).inactive_ticker_count == 0

    # Suspension: Yahoo keeps sending bars with no volume.
    _bars(db, gone, DAYS[40 : 40 + STOPPED_SESSIONS], 90.0, volume=0)
    db.commit()
    rebuild_bucket_stats(db, n_bootstrap=50)

    assert _rating(db).sample_count == 2
    assert _rating(db).provisional_close_count == 1
    assert _legacy(db) == legacy_before

    rebuild_bucket_stats(db, n_bootstrap=50)  # repeat runs do not double up
    assert _count(db, SignalProvisionalClose) == 1

    # Trading resumes: the close is dropped and the signal is pending again.
    _bars(db, gone, [DAYS[40 + STOPPED_SESSIONS]], 95.0)
    db.commit()
    rebuild_bucket_stats(db, n_bootstrap=50)

    assert _count(db, SignalProvisionalClose) == 0
    assert _rating(db).sample_count == 1
    assert _legacy(db) == legacy_before


def _rebuild_log(db: Session, caplog: pytest.LogCaptureFixture) -> list[str]:
    """The provisional-close lines of one stats rebuild."""
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app.signals.provisional"):
        rebuild_bucket_stats(db, n_bootstrap=50)
    return [r.getMessage() for r in caplog.records if r.name == "app.signals.provisional"]


def _report_line(market: str, **counts: int) -> str:
    keys = ("stopped", "zero_volume", "off_list", "closes", "new_stops", "restarts")
    values = " ".join(f"{key}={counts.get(key, 0)}" for key in keys)
    return f"provisional report market={market} {values}"


def test_stop_and_restart_are_logged_once_each(db, caplog):
    _, gone, _ = _market(db)
    assert _rebuild_log(db, caplog) == [_report_line("ALL")]

    _bars(db, gone, DAYS[40 : 40 + STOPPED_SESSIONS], 90.0, volume=0)
    db.commit()
    counts = {"stopped": 1, "zero_volume": 1, "closes": 1}
    assert _rebuild_log(db, caplog) == [
        f"provisional stop ticker=GONE market=IDX last_trade={DAYS[39]} rule=zero_volume",
        _report_line("ALL", **counts, new_stops=1),
        _report_line("IDX", **counts, new_stops=1),
    ]
    # Still stopped: counted, not logged as a new stop.
    assert _rebuild_log(db, caplog) == [
        _report_line("ALL", **counts),
        _report_line("IDX", **counts),
    ]

    traded_again = DAYS[40 + STOPPED_SESSIONS]
    _bars(db, gone, [traded_again], 95.0)
    db.commit()
    assert _rebuild_log(db, caplog) == [
        f"provisional restart ticker=GONE market=IDX last_trade={DAYS[39]} "
        f"traded_again={traded_again}",
        _report_line("ALL", restarts=1),
        _report_line("IDX", restarts=1),
    ]
    assert _count(db, SignalProvisionalClose) == 0
    assert _rebuild_log(db, caplog) == [_report_line("ALL")]


def test_off_list_stop_and_relisting_without_a_trade_are_logged(db, caplog):
    index, _, _ = _market(db)
    _sync(db, index, ["STAY"])
    assert _rebuild_log(db, caplog)[0] == (
        f"provisional stop ticker=GONE market=IDX last_trade={DAYS[39]} rule=off_list"
    )

    _sync(db, index, ["STAY", "GONE"])
    assert _rebuild_log(db, caplog)[0] == (
        f"provisional restart ticker=GONE market=IDX last_trade={DAYS[39]} traded_again=none"
    )


def test_graded_signals_on_a_stopped_stock_are_not_a_restart(db, caplog):
    _, gone, _ = _market(db)
    _bars(db, gone, DAYS[40 : 40 + STOPPED_SESSIONS], 90.0, volume=0)
    db.commit()
    _rebuild_log(db, caplog)

    for outcome in db.scalars(select(SignalOutcome).where(SignalOutcome.status == "pending")):
        outcome.status = "miss"
        outcome.raw_return_pct = outcome.exit_return_pct = -10.0
    db.commit()

    assert _rebuild_log(db, caplog) == [_report_line("ALL")]


def test_missing_bars_do_not_stop_a_listed_stock(db):
    _, gone, stay = _market(db)  # GONE is 40 sessions behind STAY but still listed
    assert stopped_tickers(db, [gone.id, stay.id]) == {}


def test_zero_volume_needs_the_full_run_of_sessions(db):
    _, gone, _ = _market(db)
    _bars(db, gone, DAYS[40 : 40 + STOPPED_SESSIONS - 1], 90.0, volume=0)
    assert stopped_tickers(db, [gone.id]) == {}

    _bars(db, gone, [DAYS[40 + STOPPED_SESSIONS - 1]], 90.0, volume=0)
    assert stopped_tickers(db, [gone.id])[gone.id].date == DAYS[39]


@pytest.mark.parametrize(
    ("sessions_after", "stopped"), [(STOPPED_SESSIONS - 1, False), (STOPPED_SESSIONS, True)]
)
def test_delisted_idx_stock_stops_after_enough_exchange_sessions(db, sessions_after, stopped):
    index = _index(db)
    gone = _ticker(db, index, "GONE", is_active=False)
    stay = _ticker(db, index, "STAY")
    _bars(db, gone, DAYS[:40], 90.0)
    _bars(db, stay, DAYS[: 40 + sessions_after], 100.0)

    assert (gone.id in stopped_tickers(db, [gone.id])) is stopped


def test_dropped_from_a_selective_index_is_not_delisted(db):
    index = _index(db, "SP500", exchange="NYSE")
    gone = _ticker(db, index, "GONE", exchange="NYSE", currency="USD", is_active=False)
    stay = _ticker(db, index, "STAY", exchange="NYSE", currency="USD")
    _bars(db, gone, DAYS[:40], 90.0)
    _bars(db, stay, DAYS[:80], 100.0)

    assert stopped_tickers(db, [gone.id]) == {}


def test_signal_on_or_after_the_last_trade_stays_pending(db):
    index = _index(db)
    gone = _ticker(db, index, "GONE")
    _bars(db, gone, DAYS[:40], 90.0)
    _bars(db, gone, DAYS[40 : 40 + STOPPED_SESSIONS], 90.0, volume=0)
    _signal(db, gone, DAYS[39])
    _signal(db, gone, DAYS[45], direction="bearish")
    db.commit()

    rebuild_bucket_stats(db, n_bootstrap=50)

    assert _count(db, SignalProvisionalClose) == 0


def test_migration_opens_periods_for_existing_memberships(scratch_db_url):
    cfg = alembic_config(scratch_db_url)
    command.upgrade(cfg, "0018")
    engine = create_engine(scratch_db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO indexes (id, code, name) VALUES (1, 'JCI', 'IDX Composite')")
            )
            conn.execute(
                text(
                    "INSERT INTO tickers (id, symbol, index_id) "
                    "VALUES (1, 'STAY', 1), (2, 'GONE', 1)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO index_tickers (index_id, ticker_id, is_active) "
                    "VALUES (1, 1, true), (1, 2, false)"
                )
            )
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT ticker_id, removed_at IS NULL, removed_at_estimated "
                    "FROM index_membership_periods ORDER BY ticker_id"
                )
            ).all()
        assert [tuple(r) for r in rows] == [(1, True, False), (2, False, True)]
    finally:
        engine.dispose()
