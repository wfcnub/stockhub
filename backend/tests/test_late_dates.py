"""Late-dated signal correction (#371)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.evaluation.synthetic import generate_synthetic_dataset
from app.models import DailyPrice, Index, SignalEvent, SignalOutcome, TechnicalIndicator, Ticker
from app.signals.late_dates import fix_late_dates
from app.signals.pipeline import backfill_signals


@pytest.fixture()
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        index = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
        db.add(index)
        db.flush()
        for symbol, bars in generate_synthetic_dataset(num_tickers=3, seed=42).items():
            ticker = Ticker(symbol=symbol, name=symbol, index_id=index.id, is_active=True)
            db.add(ticker)
            db.flush()
            for b in bars:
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
    backfill_signals(factory, index_code="JCI", n_bootstrap=50, seed=42)
    try:
        yield factory
    finally:
        engine.dispose()


def _rows(db: Session, model: Any, skip: tuple[str, ...] = ()) -> dict[Any, tuple[Any, ...]]:
    columns = [c.name for c in model.__table__.columns if c.name not in skip]
    return {
        tuple(getattr(r, k.name) for k in model.__table__.primary_key): tuple(
            getattr(r, c) for c in columns
        )
        for r in db.scalars(select(model)).all()
    }


def _snapshot(factory: sessionmaker[Session]) -> tuple[dict, dict]:
    with factory() as db:
        return _rows(db, SignalEvent), _rows(db, SignalOutcome, skip=("resolved_at",))


def _event(db: Session, *, recent: bool) -> SignalEvent:
    """A divergence or triangle event with more (or at most) 20 bars after its date."""
    events = db.scalars(
        select(SignalEvent)
        .where(SignalEvent.detector_id.in_(("divergence", "triangle")))
        .order_by(SignalEvent.signal_date.desc(), SignalEvent.id)
    ).all()
    for event in events:
        last = db.scalars(
            select(DailyPrice.date)
            .where(DailyPrice.ticker_id == event.ticker_id)
            .order_by(DailyPrice.date.desc())
            .limit(30)
        ).all()
        if (event.signal_date >= last[20]) is recent:
            return event
    raise AssertionError("no suitable event in the synthetic data")


def _make_late(factory: sessionmaker[Session], *, recent: bool = False) -> int:
    with factory() as db:
        event = _event(db, recent=recent)
        event.signal_date += timedelta(days=1 if recent else 3)
        event.entry_price = float(event.entry_price) + 1
        for outcome in db.scalars(select(SignalOutcome).where(SignalOutcome.event_id == event.id)):
            outcome.raw_return_pct = 123.0
        db.commit()
        return event.id


@pytest.mark.parametrize("workers", [1, 2])
def test_dry_run_writes_nothing_then_write_restores_and_reruns_clean(
    factory: sessionmaker[Session], workers: int
) -> None:
    original = _snapshot(factory)
    event_id = _make_late(factory)
    late = _snapshot(factory)

    dry = fix_late_dates(factory, workers=workers)
    assert (dry.late_found, dry.eligible_count, dry.events_updated) == (1, 1, 0)
    assert dry.candidates[0].event_id == event_id
    assert _snapshot(factory) == late

    done = fix_late_dates(factory, write=True, workers=workers)
    assert (done.events_updated, done.outcomes_updated, done.outcomes_inserted) == (1, 4, 0)
    assert _snapshot(factory) == original

    again = fix_late_dates(factory, write=True, workers=workers)
    assert (again.late_found, again.events_updated) == (0, 0)
    assert _snapshot(factory) == original


def test_one_young_idx_row_blocks_every_idx_row(factory: sessionmaker[Session]) -> None:
    _make_late(factory)
    _make_late(factory, recent=True)
    late = _snapshot(factory)

    summary = fix_late_dates(factory, write=True, workers=1)

    assert summary.idx_blocked
    assert (summary.idx_late_count, summary.eligible_count, summary.events_updated) == (2, 0, 0)
    assert _snapshot(factory) == late


def test_narrowed_run_never_writes_idx(factory: sessionmaker[Session]) -> None:
    event_id = _make_late(factory)
    with factory() as db:
        symbol = db.scalar(
            select(Ticker.symbol)
            .join(SignalEvent, SignalEvent.ticker_id == Ticker.id)
            .where(SignalEvent.id == event_id)
        )
    late = _snapshot(factory)

    summary = fix_late_dates(factory, symbols=[symbol], write=True, workers=1)

    assert (summary.idx_late_count, summary.idx_blocked, summary.events_updated) == (1, True, 0)
    assert _snapshot(factory) == late
