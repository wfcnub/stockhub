"""Edge labels come from the ticker's home index scope (#318), with a per-group bootstrap (#319).

``signal_bucket_stats`` keeps one row per scope: ``ALL`` plus each index code. Since the US ETF
pilot (#142), ``ALL`` mixes IDX and US outcomes, so an IDX ticker's label must come from JCI and
must not move when US events are added.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.alerts.service import _audit_by_event
from app.detectors import get_detector
from app.models import DailyPrice, Index, SignalBucketStats, SignalEvent, SignalOutcome, Ticker
from app.signals.confluence import PendingSignal, _attach_stats
from app.signals.edge import EDGE, NO_EDGE, UNPROVEN, annotate_screener_rows
from app.signals.stats import (
    SCOPE_ALL,
    compute_strategy_bucket_hash,
    group_rng,
    rebuild_bucket_stats,
)

STRATEGY = "BULLISH_CONFIRMED"
D0 = date(2022, 1, 3)


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def _index(db: Session, code: str) -> Index:
    idx = Index(code=code, name=code)
    db.add(idx)
    db.flush()
    return idx


def _ticker(db: Session, symbol: str, idx: Index, exchange: str = "IDX") -> Ticker:
    t = Ticker(symbol=symbol, index_id=idx.id, exchange=exchange)
    db.add(t)
    db.flush()
    return t


# --------------------------------------------------------------------------- read path (#318)


def _stat_row(
    scope: str, ci: tuple[float, float], expectancy: float | None = None
) -> SignalBucketStats:
    det = get_detector("divergence")
    return SignalBucketStats(
        detector_id=det.id,
        detector_version=det.version,
        bucket_hash=compute_strategy_bucket_hash(STRATEGY),
        horizon_bars=det.grading_config.default_horizon,
        scope=scope,
        bucket={"strategy": STRATEGY},
        n=500,
        low_sample=False,
        expectancy_pct=expectancy,
        baseline_excess_pct=(ci[0] + ci[1]) / 2,
        baseline_excess_ci_low=ci[0],
        baseline_excess_ci_high=ci[1],
        computed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
    )


def _event(t: Ticker, key: str) -> SignalEvent:
    det = get_detector("divergence")
    return SignalEvent(
        ticker_id=t.id,
        detector_id=det.id,
        detector_version=det.version,
        params_hash="p",
        dedup_key=key,
        signal_date=date(2026, 12, 10),
        direction="bullish",
        sub_type="regular",
        entry_price=100.0,
        geometry={},
        context={"strategy_type": STRATEGY},
        bucket={},
    )


def _labels(db: Session, bbca: Ticker, spy: Ticker, jci: Index, us: Index) -> dict[str, tuple]:
    """BBCA's and SPY's label from the screener, confluence and alerts read paths."""
    rows = [
        {"exchange": "IDX", "symbol": "BBCA", "strategy_type": STRATEGY},
        {"exchange": "US", "symbol": "SPY", "strategy_type": STRATEGY},
    ]
    annotate_screener_rows(db, "divergence", rows, lambda r: r.get("strategy_type"))

    det = get_detector("divergence")
    pending = [
        PendingSignal(
            event_id=0,
            ticker_id=t.id,
            symbol=t.symbol,
            index_id=idx.id,
            detector=det,
            strategy_id=STRATEGY,
            direction="bullish",
            sub_type="regular",
            signal_date=date(2026, 12, 10),
            age_bars=0,
            invalidation_level=None,
        )
        for t, idx in ((bbca, jci), (spy, us))
    ]
    _attach_stats(db, pending)

    events = [_event(bbca, f"b{len(rows)}"), _event(spy, f"s{len(rows)}")]
    db.add_all(events)
    db.flush()
    audit = _audit_by_event(db, [(events[0], bbca, jci), (events[1], spy, us)])
    db.execute(delete(SignalEvent).where(SignalEvent.id.in_([e.id for e in events])))
    db.flush()

    return {
        "BBCA": (
            rows[0]["edge_status"],
            pending[0].edge_status,
            audit[events[0].id]["edge_status"],
        ),
        "SPY": (rows[1]["edge_status"], pending[1].edge_status, audit[events[1].id]["edge_status"]),
    }


def test_idx_label_ignores_us_rows_in_all_and_falls_back_to_all(db_session: Session) -> None:
    db = db_session
    jci, us = _index(db, "JCI"), _index(db, "US_ETF")
    bbca = _ticker(db, "BBCA", jci)
    spy = _ticker(db, "SPY", us, exchange="US")
    # Before any US data: JCI and ALL agree.
    db.add_all([_stat_row("JCI", (0.2, 1.5)), _stat_row(SCOPE_ALL, (0.2, 1.5))])
    db.commit()
    before = _labels(db, bbca, spy, jci, us)
    assert before["BBCA"] == (EDGE, EDGE, EDGE)
    # No US_ETF row yet: unproven, never the pooled ALL row, which is mostly IDX (review of #320).
    assert before["SPY"] == (UNPROVEN, UNPROVEN, UNPROVEN)

    # US outcomes arrive: ALL flips to no_edge and a US_ETF row appears.
    all_row = db.scalars(
        select(SignalBucketStats).where(SignalBucketStats.scope == SCOPE_ALL)
    ).one()
    all_row.baseline_excess_ci_low, all_row.baseline_excess_ci_high = -1.5, -0.2
    db.add(_stat_row("US_ETF", (-2.0, -0.5)))
    db.commit()
    after = _labels(db, bbca, spy, jci, us)
    assert after["BBCA"] == before["BBCA"] == (EDGE, EDGE, EDGE)
    assert after["SPY"] == (NO_EDGE, NO_EDGE, NO_EDGE)  # its own home scope now


def test_screener_expectancy_comes_from_the_same_row_as_the_badge(db_session: Session) -> None:
    """#324: the row's ``expectancy_pct`` and ``edge_status`` share one home-scope row."""
    db = db_session
    jci, us = _index(db, "JCI"), _index(db, "US_ETF")
    _ticker(db, "BBCA", jci)
    _ticker(db, "SPY", us, exchange="US")
    db.add_all(
        [
            _stat_row("JCI", (0.2, 1.5), expectancy=1.25),
            _stat_row(SCOPE_ALL, (-1.5, -0.2), expectancy=-3.0),  # pooled: must not leak
        ]
    )
    db.commit()
    rows: list[dict] = [
        {"exchange": "IDX", "symbol": "BBCA", "strategy_type": STRATEGY},
        {"exchange": "US", "symbol": "SPY", "strategy_type": STRATEGY},  # no US_ETF row
        {"exchange": "IDX", "symbol": "BBCA", "strategy_type": None},  # not gradable
    ]
    annotate_screener_rows(db, "divergence", rows, lambda r: r.get("strategy_type"))
    assert [(r["edge_status"], r["expectancy_pct"]) for r in rows] == [
        (EDGE, 1.25),
        (UNPROVEN, None),
        (UNPROVEN, None),
    ]

    unknown = [{"symbol": "BBCA", "strategy_type": STRATEGY}]
    annotate_screener_rows(db, "no_such_detector", unknown, lambda r: r.get("strategy_type"))
    assert unknown[0]["expectancy_pct"] is None


def test_home_scope_without_row_is_unproven_not_all(db_session: Session) -> None:
    db = db_session
    jci, us = _index(db, "JCI"), _index(db, "US_ETF")
    bbca = _ticker(db, "BBCA", jci)
    spy = _ticker(db, "SPY", us, exchange="US")
    db.add(_stat_row(SCOPE_ALL, (-1.5, -0.2)))
    db.commit()
    labels = _labels(db, bbca, spy, jci, us)
    assert labels["BBCA"] == (UNPROVEN, UNPROVEN, UNPROVEN)
    assert labels["SPY"] == (UNPROVEN, UNPROVEN, UNPROVEN)


def test_listing_without_home_index_uses_all(db_session: Session) -> None:
    # tickers.index_id is NOT NULL, so only a row whose listing is unknown has no home index.
    db = db_session
    db.add(_stat_row(SCOPE_ALL, (-1.5, -0.2)))
    db.commit()
    rows = [{"exchange": "IDX", "symbol": "NOPE", "strategy_type": STRATEGY}]
    annotate_screener_rows(db, "divergence", rows, lambda r: r.get("strategy_type"))
    assert rows[0]["edge_status"] == NO_EDGE


# --------------------------------------------------------------------------- rebuild (#319)


def _prices_and_events(db: Session, idx: Index, prefix: str, exchange: str, seed: int) -> None:
    """Three tickers with 400 bars each and 40 graded divergence events between them."""
    rng = np.random.default_rng(seed)
    days: list[date] = []
    d = D0
    while len(days) < 400:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    tickers = []
    for k in range(3):
        t = _ticker(db, f"{prefix}{k}", idx, exchange)
        closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, len(days))))
        db.add_all(
            DailyPrice(ticker_id=t.id, date=dd, close=float(c)) for dd, c in zip(days, closes)
        )
        tickers.append(t)
    for k in range(40):
        e = SignalEvent(
            ticker_id=tickers[k % 3].id,
            detector_id="divergence",
            detector_version="1.0.0",
            params_hash="p",
            dedup_key=f"{prefix}{k}",
            signal_date=days[250 + 3 * k],
            direction="bullish",
            sub_type="regular",
            entry_price=1.0,
            geometry={},
            context={"strategy_type": ("BULLISH_CONFIRMED", "BULLISH_AGGRESSIVE")[k % 2]},
            bucket={"trend": ("with_trend", "counter")[k % 3 == 0]},
        )
        db.add(e)
        db.flush()
        for h in (10, 20):
            db.add(
                SignalOutcome(
                    event_id=e.id,
                    horizon_bars=h,
                    status="hit" if rng.random() < 0.55 else "miss",
                    exit_return_pct=float(rng.normal(0.5, 4.0)),
                    fee_bps=40.0,
                )
            )
    db.commit()


CI_COLS = (
    "n",
    "ci_low",
    "ci_high",
    "win_rate_ci_low",
    "win_rate_ci_high",
    "baseline_excess_ci_low",
    "baseline_excess_ci_high",
)


def _snapshot(db: Session, scope: str | None = None) -> dict[tuple, tuple]:
    rebuild_bucket_stats(db, detector_ids=["divergence"], n_bootstrap=200)
    db.commit()
    stmt = select(SignalBucketStats)
    if scope:
        stmt = stmt.where(SignalBucketStats.scope == scope)
    return {
        (r.bucket_hash, r.horizon_bars, r.scope): tuple(getattr(r, c) for c in CI_COLS)
        for r in db.scalars(stmt)
    }


def test_rebuild_jci_stats_do_not_move_when_us_events_are_added(db_session: Session) -> None:
    db = db_session
    jci = _index(db, "JCI")
    _prices_and_events(db, jci, "J", "IDX", seed=1)

    first = _snapshot(db)
    assert _snapshot(db) == first  # same inputs, same CIs, run after run
    jci_rows = {k: v for k, v in first.items() if k[2] == "JCI"}
    all_rows = {k: v for k, v in first.items() if k[2] == SCOPE_ALL}
    assert jci_rows and any(v[5] is not None for v in jci_rows.values())  # excess CIs exist
    # Only JCI data so far: the two scopes hold the same events and must give the same CIs.
    assert {k[:2]: v for k, v in jci_rows.items()} == {k[:2]: v for k, v in all_rows.items()}

    us = _index(db, "US_ETF")
    _prices_and_events(db, us, "U", "US", seed=2)
    after = _snapshot(db)
    assert {k: v for k, v in after.items() if k[2] == "JCI"} == jci_rows
    assert any(k[2] == "US_ETF" for k in after)
    assert {k: v for k, v in after.items() if k[2] == SCOPE_ALL} != all_rows  # ALL did move


def test_group_rng_is_keyed_by_group_not_order() -> None:
    a = group_rng(42, "divergence", "1.0.0", "all", 20).random(5)
    b = group_rng(42, "divergence", "1.0.0", "all", 20).random(5)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, group_rng(42, "divergence", "1.0.0", "all", 10).random(5))
    assert not np.array_equal(a, group_rng(42, "divergence", "1.0.0", "strat:x", 20).random(5))
    assert not np.array_equal(a, group_rng(7, "divergence", "1.0.0", "all", 20).random(5))
