"""Stats rebuild memory bound for a large detector (#277)."""

from __future__ import annotations

import tracemalloc
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, func, insert, select
from sqlalchemy.orm import Session

from app.models import DailyPrice, Index, Ticker
from app.models.signal import SignalBucketStats, SignalEvent, SignalOutcome
from app.signals.stats import rebuild_bucket_stats

N_EVENTS = 30_000
# Measured with tracemalloc on this data: 21 MB streamed, 73 MB for the old list-of-rows build.
PEAK_LIMIT_MB = 40.0


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def test_rebuild_peak_memory_is_bounded(db_session: Session) -> None:
    db = db_session
    idx = Index(code="JCI", name="Jakarta")
    db.add(idx)
    db.flush()
    tickers = [Ticker(symbol=f"T{k:03d}", index_id=idx.id) for k in range(60)]
    db.add_all(tickers)
    db.flush()
    d0 = date(2020, 1, 6)
    for t in tickers:
        db.add_all(
            DailyPrice(
                ticker_id=t.id,
                date=d0 + timedelta(days=k),
                open=100,
                high=100,
                low=100,
                close=100 + (k % 7),
                volume=1,
            )
            for k in range(60)
        )
    db.commit()
    db.execute(
        insert(SignalEvent),
        [
            {
                "ticker_id": tickers[k % 60].id,
                "detector_id": "mean_reversion",
                "detector_version": "1.0.0",
                "params_hash": "p",
                "dedup_key": f"e{k}",
                "signal_date": d0 + timedelta(days=k % 1500),
                "direction": "bullish" if k % 3 else "bearish",
                "sub_type": "oversold" if k % 2 else "overbought",
                "entry_price": 1.0,
                "bucket": {"trend": ("with_trend", "counter")[k % 2], "v": str(k % 9)},
                "context": {"note": "x" * 200},
            }
            for k in range(N_EVENTS)
        ],
    )
    ids = [i for (i,) in db.execute(select(SignalEvent.id).order_by(SignalEvent.id)).all()]
    db.execute(
        insert(SignalOutcome),
        [
            {
                "event_id": eid,
                "horizon_bars": 20,
                "status": ("hit", "miss", "invalidated")[k % 3],
                "exit_return_pct": (k % 11) - 5.0,
                "net_return_pct": (k % 11) - 5.0,
                "exit_bar": 5,
                "fee_bps": 40.0,
                "mfe_pct": 1.0,
                "mae_pct": -1.0,
            }
            for k, eid in enumerate(ids)
        ],
    )
    db.commit()
    db.expunge_all()

    tracemalloc.start()
    try:
        rows = rebuild_bucket_stats(db, detector_ids=["mean_reversion"], n_bootstrap=50)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert rows > 0
    assert peak / 1e6 < PEAK_LIMIT_MB, f"peak {peak / 1e6:.1f} MB"
    n_all = db.execute(
        select(SignalBucketStats.n).where(
            SignalBucketStats.detector_id == "mean_reversion",
            SignalBucketStats.bucket_hash == "all",
            SignalBucketStats.scope == "ALL",
        )
    ).scalar_one()
    assert n_all == N_EVENTS
    assert db.execute(select(func.count()).select_from(SignalBucketStats)).scalar_one() == rows
