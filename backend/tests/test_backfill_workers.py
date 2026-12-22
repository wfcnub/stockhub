"""Signal backfill over several processes (#376)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.evaluation.synthetic import generate_synthetic_dataset
from app.models import (
    DailyPrice,
    Index,
    SignalBucketStats,
    SignalEvent,
    SignalOutcome,
    TechnicalIndicator,
    Ticker,
)
from app.signals.__main__ import build_parser
from app.signals.pipeline import backfill_signals

SKIP = {"id", "event_id", "created_at", "updated_at", "resolved_at"}


@pytest.fixture()
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        index = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
        db.add(index)
        db.flush()
        for symbol, bars in generate_synthetic_dataset(num_tickers=5, seed=42).items():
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
                        volume=int(b.volume or 100_000),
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
    try:
        yield factory
    finally:
        engine.dispose()


def _columns(model: type) -> list:
    return [c for c in model.__table__.columns if c.name not in SKIP]  # type: ignore[attr-defined]


def _stored(factory: sessionmaker[Session]) -> tuple[list, list, list]:
    """Every signal, outcome and mark, without row ids and write times."""
    with factory() as db:
        events = db.execute(select(*_columns(SignalEvent))).all()
        outcomes = db.execute(
            select(
                SignalEvent.ticker_id,
                SignalEvent.detector_id,
                SignalEvent.dedup_key,
                *_columns(SignalOutcome),
            ).join(SignalEvent, SignalEvent.id == SignalOutcome.event_id)
        ).all()
        marked = db.scalars(select(Ticker.id).where(Ticker.signals_backfilled_at.isnot(None))).all()
    return sorted(map(repr, events)), sorted(map(repr, outcomes)), sorted(marked)


def _clear(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        db.execute(text("DELETE FROM signal_events"))
        db.execute(text("DELETE FROM signal_bucket_stats"))
        db.execute(text("UPDATE tickers SET signals_backfilled_at = NULL"))
        db.commit()


def test_one_and_two_workers_store_the_same(factory: sessionmaker[Session]) -> None:
    one = backfill_signals(factory, index_code="JCI", n_bootstrap=20)
    expected = _stored(factory)
    assert expected[0] and expected[1] and len(expected[2]) == 5
    _clear(factory)

    two = backfill_signals(factory, index_code="JCI", n_bootstrap=20, workers=2)
    assert _stored(factory) == expected
    for field in (
        "tickers_processed",
        "events_inserted",
        "outcomes_inserted",
        "outcomes_resolved",
        "bucket_rows_rebuilt",
    ):
        assert getattr(two, field) == getattr(one, field), field

    again = backfill_signals(factory, index_code="JCI", workers=2, rebuild_stats=False)
    assert (again.tickers_processed, again.events_inserted, again.outcomes_inserted) == (5, 0, 0)
    assert _stored(factory) == expected


def test_failed_worker_fails_the_job_and_a_rerun_completes_it(
    factory: sessionmaker[Session],
) -> None:
    backfill_signals(factory, n_bootstrap=20)
    expected = _stored(factory)
    _clear(factory)
    with factory() as db:
        broken = db.scalar(select(func.max(Ticker.id)))
        db.execute(
            text(
                "CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
                "$$ BEGIN RAISE EXCEPTION 'refused for the test'; END $$"
            )
        )
        db.execute(
            text(
                "CREATE TRIGGER refuse BEFORE INSERT ON signal_events FOR EACH ROW "
                f"WHEN (NEW.ticker_id = {broken}) EXECUTE FUNCTION refuse()"
            )
        )
        db.commit()

    with pytest.raises(Exception, match="refused for the test"):
        backfill_signals(factory, n_bootstrap=20, workers=2)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(SignalBucketStats)) == 0
        assert db.scalar(select(Ticker.signals_backfilled_at).where(Ticker.id == broken)) is None
        db.execute(text("DROP FUNCTION refuse() CASCADE"))
        db.commit()

    backfill_signals(factory, n_bootstrap=20, workers=2)
    assert _stored(factory) == expected


def test_selection_and_defaults(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        symbols = list(db.scalars(select(Ticker.symbol).order_by(Ticker.symbol)))
        db.execute(
            text("UPDATE tickers SET is_active = false WHERE symbol = :s"), {"s": symbols[0]}
        )
        db.commit()
    run = backfill_signals(
        factory,
        symbols=[f"{symbols[0]}.JK", symbols[1], symbols[2]],
        detector_ids=["divergence"],
        active_only=True,
        rebuild_stats=False,
        workers=2,
    )
    assert run.tickers_processed == 2
    none = backfill_signals(factory, symbols=["NOPE"], rebuild_stats=False, workers=2)
    assert none.tickers_processed == 0
    with pytest.raises(ValueError, match="at least 1"):
        backfill_signals(factory, workers=0)
    assert build_parser().parse_args(["backfill"]).workers == 1
