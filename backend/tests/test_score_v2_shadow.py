"""Hidden score_v2 forward shadow (#342): point-in-time log, write-once, JCI only."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import app.sync.__main__ as sync_main
from app.detectors import list_detectors
from app.evaluation.score_v2_shadow import log_shadow_scores
from app.models import (
    DailyPrice,
    Index,
    ScoreShadowDay,
    ScoreShadowRow,
    SignalBucketStats,
    SignalEvent,
    SignalOutcome,
    Ticker,
)
from app.signals.stats import compute_strategy_bucket_hash
from app.sync import runner

TODAY = date(2026, 12, 10)
AFTER_CLOSE = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)  # 18:00 Jakarta


@pytest.fixture()
def db(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def _sessions(n: int) -> list[date]:
    days: list[date] = []
    d = TODAY
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return sorted(days)


@pytest.fixture()
def market(db: Session) -> None:
    """Twelve JCI tickers, liquidity rising T00..T11 (T00-T03 bottom tier), T11 inactive."""
    version = next(d.version for d in list_detectors() if d.id == "divergence")
    index = Index(code="JCI", name="Jakarta")
    db.add(index)
    db.flush()
    days = _sessions(30)
    tickers: list[Ticker] = []
    for i in range(12):
        t = Ticker(symbol=f"T{i:02d}", index_id=index.id, is_active=i != 11)
        db.add(t)
        db.flush()
        tickers.append(t)
        for d in days:
            db.add(
                DailyPrice(
                    ticker_id=t.id,
                    date=d,
                    open=100.0,
                    high=100.0,
                    low=100.0,
                    close=100.0,
                    volume=1000 * (i + 1),
                )
            )

    def event(i: int, age: int, strategy: str, *, direction="bullish", status="pending"):
        e = SignalEvent(
            ticker_id=tickers[i].id,
            detector_id="divergence",
            detector_version=version,
            params_hash="p",
            dedup_key=f"{i}-{age}-{strategy}",
            signal_date=days[-1 - age],
            direction=direction,
            sub_type=strategy,
            entry_price=100.0,
            invalidation_level=90.0 if direction == "bullish" else 120.0,
            target_level=None,
            geometry={},
            context={"strategy_type": strategy},
            bucket={},
        )
        db.add(e)
        db.flush()
        db.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=20,
                status=status,
                exit_return_pct=None if status == "pending" else 1.0,
                fee_bps=0.0,
            )
        )

    def stats(strategy: str, horizon: int, excess: float, ci: tuple[float, float]):
        db.add(
            SignalBucketStats(
                detector_id="divergence",
                detector_version=version,
                bucket_hash=compute_strategy_bucket_hash(strategy),
                horizon_bars=horizon,
                scope="JCI",
                bucket={},
                n=400,
                hits=200,
                misses=200,
                invalidated=0,
                pending=0,
                win_rate=0.5,
                expectancy_pct=0.1,
                baseline_excess_pct=excess,
                baseline_excess_ci_low=ci[0],
                baseline_excess_ci_high=ci[1],
                low_sample=False,
                computed_at=AFTER_CLOSE,
            )
        )

    event(8, 2, "BULLISH_CONFIRMED")
    event(11, 0, "BULLISH_CONFIRMED")  # inactive ticker: included
    event(0, 0, "BULLISH_CONFIRMED")  # bottom liquidity tier: gated out
    event(5, 1, "BULLISH_WEAK")  # unproven: eligible, edge term 0
    event(9, 1, "BULLISH_BAD")  # no_edge only: not eligible
    event(10, 25, "BULLISH_CONFIRMED")  # older than the horizon
    event(6, 1, "BEARISH_GOOD", direction="bearish")  # no bullish signal
    event(1, 28, "BULLISH_CONFIRMED", status="hit")  # the bullish signal behind the stats
    for h, e in {5: 0.5, 10: 1.0, 20: 1.5}.items():
        stats("BULLISH_CONFIRMED", h, e, (0.4, 2.6))
    stats("BULLISH_BAD", 20, -1.5, (-2.5, -0.5))
    stats("BEARISH_GOOD", 20, 1.0, (0.4, 1.6))  # edge, but no bullish signal: not counted
    db.commit()


def _rows(db: Session) -> dict[str, ScoreShadowRow]:
    return {r.symbol: r for r in db.scalars(select(ScoreShadowRow))}


def test_logs_terms_gate_inputs_and_health_counts(db: Session, market: None) -> None:
    day = log_shadow_scores(db, now=AFTER_CLOSE)

    assert day is not None and day.log_date == TODAY
    assert (day.candidates, day.eligible_rows, day.distinct_scores) == (5, 3, 3)
    assert day.edge_strategies == 1
    assert day.edge_strategy_keys[0][2] == "BULLISH_CONFIRMED"
    rows = _rows(db)
    assert {s: r.score for s, r in rows.items()} == {
        "T00": None,
        "T05": 30.0,
        "T08": 67.5,
        "T09": None,
        "T11": 70.0,
    }
    t08 = rows["T08"]
    assert (t08.agreement, t08.freshness, t08.edge) == (0.5, 0.9, 1.0)
    assert t08.signals[0]["edge_status"] == "edge"
    assert t08.signals[0]["detector_version"]
    assert (rows["T00"].liquidity_tier, rows["T00"].has_viable_signal) == ("low", True)
    assert rows["T09"].has_viable_signal is False


def test_logged_day_is_never_rewritten(db: Session, market: None) -> None:
    log_shadow_scores(db, now=AFTER_CLOSE)
    db.query(SignalBucketStats).delete()  # a later rebuild changes edge_status
    db.commit()

    assert log_shadow_scores(db, now=AFTER_CLOSE) is None
    assert _rows(db)["T08"].score == 67.5
    for statement in (
        "UPDATE score_shadow_rows SET score = 1",
        "DELETE FROM score_shadow_rows",
        "UPDATE score_shadow_days SET candidates = 0",
    ):
        with pytest.raises(DBAPIError, match="write-once"):
            db.execute(text(statement))
        db.rollback()


def test_no_session_today_logs_nothing(db: Session, market: None) -> None:
    """A weekend, holiday or missed day: the last session is not backfilled."""
    assert log_shadow_scores(db, now=AFTER_CLOSE + timedelta(days=1)) is None
    assert db.scalar(select(func.count()).select_from(ScoreShadowDay)) == 0


@pytest.mark.parametrize(("scanned", "calls"), [("JCI", 1), ("SP500", 0), (None, 0)])
def test_sync_logs_only_after_a_successful_jci_scan(
    monkeypatch: pytest.MonkeyPatch, scanned: str | None, calls: int
) -> None:
    logged: list[object] = []
    monkeypatch.setattr(runner, "recover_stale_jobs", lambda *a, **k: [])
    monkeypatch.setattr(
        runner, "run_job", lambda *a, **k: runner.JobOutcome("s", "completed", runner.EXIT_OK)
    )
    monkeypatch.setattr(sync_main, "_run_post_sync_signals", lambda *a, **k: scanned)
    monkeypatch.setattr(sync_main, "_run_post_sync_shadow", logged.append)
    monkeypatch.setattr(sync_main, "_run_post_sync_alerts", lambda *a: None)

    assert sync_main.main(["run", "--index", "JCI"]) == 0
    assert len(logged) == calls
