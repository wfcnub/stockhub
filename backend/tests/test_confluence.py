"""Signal confluence score (#151): pure components and the /signals/confluence endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import list_detectors
from app.main import app
from app.models import (
    DailyPrice,
    Index,
    KeyMetric,
    SignalBucketStats,
    SignalEvent,
    SignalOutcome,
    Ticker,
)
from app.signals.confluence import (
    PendingSignal,
    TickerFacts,
    agreement,
    decay_clock,
    drop_stale_and_duplicates,
    freshness,
    is_invalidated,
    liquidity_component,
    percentile_rank,
    score_ticker,
)
from app.signals.stats import compute_strategy_bucket_hash

# ----------------------------------------------------------------------------- pure


def test_percentile_rank_best_is_one_and_ties_share_upper_rank():
    assert percentile_rank([1.0, 2.0, 3.0, 4.0], 4.0) == 1.0
    assert percentile_rank([1.0, 2.0, 2.0, 4.0], 2.0) == 0.75
    assert percentile_rank([], 1.0) == 0.0


@pytest.mark.parametrize(
    ("excess", "window", "half"),
    [
        ({5: 0.2, 10: 0.6, 20: 1.0, 60: 0.4}, 20, 8.75),  # half of 1.0 reached between 5 and 10
        ({5: 1.0, 10: 0.5, 20: 0.1, 60: -0.2}, 5, 2.5),  # interpolated from E(0)=0
        ({5: -0.1, 10: -0.3, 20: 0.0, 60: None}, None, None),  # no positive excess: no window
        ({}, None, None),
    ],
)
def test_decay_clock(excess, window, half):
    w, h = decay_clock(excess)
    assert w == window
    if half is None:
        assert h is None
    else:
        assert h == pytest.approx(half, abs=0.01)


def test_component_bounds():
    assert freshness(0, 20) == 1.0
    assert freshness(10, 20) == 0.5
    assert freshness(30, 20) == 0.0
    assert freshness(0, None) == 0.0
    # opposite-direction signals subtract; clamped to [0, 1]
    assert agreement(2, 0, 2) == 1.0
    assert agreement(1, 1, 2) == 0.0
    assert agreement(1, 2, 2) == 0.0
    assert agreement(3, 0, 2) == 1.0
    # liquidity saturates at the median: screens thin names, does not reward mega-caps
    assert liquidity_component(0.25) == 0.5
    assert liquidity_component(0.5) == 1.0
    assert liquidity_component(0.99) == 1.0
    assert liquidity_component(None) == 0.0


def test_invalidation_by_direction():
    assert is_invalidated("bullish", 90.0, 95.0)
    assert not is_invalidated("bullish", 96.0, 95.0)
    assert is_invalidated("bearish", 110.0, 105.0)
    assert not is_invalidated("bullish", None, 95.0)
    assert not is_invalidated("bullish", 90.0, None)


def _sig(event_id, ticker_id, *, age=1, day=date(2026, 12, 9), inv=95.0, strategy="S"):
    detector = list_detectors()[0]
    return PendingSignal(
        event_id=event_id,
        ticker_id=ticker_id,
        symbol=f"T{ticker_id}",
        index_id=1,
        detector=detector,
        strategy_id=strategy,
        direction="bullish",
        sub_type="regular",
        signal_date=day,
        age_bars=age,
        invalidation_level=inv,
    )


def test_drop_stale_invalidated_and_duplicates():
    signals = [
        _sig(1, 1, day=date(2026, 12, 1), age=6),
        _sig(2, 1, day=date(2026, 12, 8), age=2),  # newer repeat of the same strategy wins
        _sig(3, 2, age=25),  # older than the 20-bar horizon: stale grading
        _sig(4, 3, inv=105.0),  # bullish, close 100 is already below invalidation 105
        _sig(5, 4, strategy="OTHER"),
    ]
    kept = drop_stale_and_duplicates(signals, {1: 100.0, 2: 100.0, 3: 100.0, 4: 100.0})
    assert sorted(s.event_id for s in kept) == [2, 5]


def test_no_edge_signals_do_not_add_agreement():
    div, tri = (next(d for d in list_detectors() if d.id == i) for i in ("divergence", "triangle"))
    a, b = _sig(1, 1), _sig(2, 1, strategy="BREAKOUT_BULLISH")
    a.detector, b.detector = div, tri
    a.edge_status, b.edge_status = "unproven", "no_edge"
    facts = TickerFacts(1, "T1", "JCI", None, signals=[a, b])
    weights = {
        "edge": 0.0,
        "agreement": 1.0,
        "freshness": 0.0,
        "liquidity": 0.0,
        "fundamentals": 0.0,
    }
    row = score_ticker(facts, "bullish", edge_universe=[], able_detectors=2, weights=weights)
    assert row["components"]["agreement"] == 0.5  # the no_edge triangle does not count
    b.edge_status = "unproven"
    row = score_ticker(facts, "bullish", edge_universe=[], able_detectors=2, weights=weights)
    assert row["components"]["agreement"] == 1.0
    assert row["score"] == 100.0


FUND_ONLY = {"edge": 0.0, "agreement": 0.0, "freshness": 0.0, "liquidity": 0.0, "fundamentals": 1.0}


@pytest.mark.parametrize(
    ("roe_pct", "pbv_pct", "expected", "missing"),
    [
        (0.98, None, 0.74, ["pbv"]),  # #233: a missing P/BV no longer lifts the score
        (None, 0.98, 0.74, ["roe"]),
        (None, None, 0.5, ["roe", "pbv"]),
        (0.98, 0.5, 0.74, []),
    ],
)
def test_missing_fundamental_scores_neutral(roe_pct, pbv_pct, expected, missing):
    facts = TickerFacts(1, "T1", "JCI", None, liquidity_pct=0.5, roe_pct=roe_pct, pbv_pct=pbv_pct)
    row = score_ticker(facts, "bullish", edge_universe=[], able_detectors=2, weights=FUND_ONLY)
    assert row["components"]["fundamentals"] == pytest.approx(expected)
    assert row["missing"] == missing


def test_score_is_null_when_only_no_edge_or_no_signals():
    """#331: all-no_edge or empty direction signals return score=None with components intact."""
    no_edge_sig = _sig(1, 1)
    no_edge_sig.edge_status = "no_edge"
    facts_no_edge = TickerFacts(
        1, "T1", "JCI", None, liquidity_pct=0.9, roe_pct=0.9, pbv_pct=0.9, signals=[no_edge_sig]
    )
    row = score_ticker(
        facts_no_edge, "bullish", edge_universe=[], able_detectors=2, weights=FUND_ONLY
    )
    assert row["score"] is None
    assert row["score_reason"] == "no proven signal"
    assert set(row["components"]) == {
        "edge",
        "agreement",
        "freshness",
        "liquidity",
        "fundamentals",
    }
    assert row["components"]["fundamentals"] == pytest.approx(0.9)
    assert row["components"]["liquidity"] == pytest.approx(1.0)

    # Empty signals in requested direction -> also null score
    facts_empty = TickerFacts(2, "T2", "JCI", None, liquidity_pct=0.8, roe_pct=0.8, pbv_pct=0.8)
    empty_row = score_ticker(
        facts_empty, "bullish", edge_universe=[], able_detectors=2, weights=FUND_ONLY
    )
    assert empty_row["score"] is None
    assert empty_row["score_reason"] == "no proven signal"

    # Mixing no_edge with one unproven signal keeps a numeric score
    unproven_sig = _sig(2, 1, strategy="OTHER")
    unproven_sig.edge_status = "unproven"
    facts_mixed = TickerFacts(
        1,
        "T1",
        "JCI",
        None,
        liquidity_pct=0.9,
        roe_pct=0.9,
        pbv_pct=0.9,
        signals=[no_edge_sig, unproven_sig],
    )
    mixed_row = score_ticker(
        facts_mixed, "bullish", edge_universe=[], able_detectors=2, weights=FUND_ONLY
    )
    assert mixed_row["score"] == pytest.approx(90.0)
    assert mixed_row["score_reason"] is None


# ----------------------------------------------------------------------------- API

TODAY = date(2026, 12, 10)


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _sessions(n: int) -> list[date]:
    days: list[date] = []
    d = TODAY
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return sorted(days)


def _stats(db: Session, strategy: str, horizon: int, *, excess: float, ci=(0.0, 0.0), low=False):
    db.add(
        SignalBucketStats(
            detector_id="divergence",
            detector_version=next(d.version for d in list_detectors() if d.id == "divergence"),
            bucket_hash=compute_strategy_bucket_hash(strategy),
            horizon_bars=horizon,
            scope="JCI",  # the tickers' home index (#318)
            bucket={},
            n=10 if low else 400,
            hits=200,
            misses=200,
            invalidated=0,
            pending=0,
            win_rate=0.5,
            expectancy_pct=0.1,
            ci_low=None,
            ci_high=None,
            win_rate_ci_low=None,
            win_rate_ci_high=None,
            avg_mfe_pct=None,
            avg_mae_pct=None,
            invalidation_rate=None,
            baseline_excess_pct=excess,
            baseline_excess_ci_low=ci[0],
            baseline_excess_ci_high=ci[1],
            low_sample=low,
            computed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        )
    )


@pytest.fixture()
def market(db_session: Session) -> dict[str, Ticker]:
    """Six JCI banks with prices and fundamentals; signals on three of them."""
    db = db_session
    index = Index(code="JCI", name="Jakarta")
    db.add(index)
    db.flush()
    days = _sessions(30)
    tickers: dict[str, Ticker] = {}
    # symbol: (close, volume, roe, pbv)
    spec = {
        "AAAA": (100.0, 5_000_000, 20.0, 1.0),
        "BBBB": (100.0, 1_000_000, 10.0, 3.0),
        "CCCC": (100.0, 100_000, 5.0, -2.0),  # negative equity: P/BV missing, not "cheap"
        "DDDD": (100.0, 3_000_000, 15.0, 57_000.0),  # bad data: P/BV missing
        "EEEE": (100.0, 2_000_000, 12.0, 2.0),
        "FFFF": (100.0, 4_000_000, 8.0, 1.5),
    }
    for symbol, (close, volume, roe, pbv) in spec.items():
        t = Ticker(symbol=symbol, index_id=index.id, sector="Financials")
        db.add(t)
        db.flush()
        tickers[symbol] = t
        for d in days:
            db.add(
                DailyPrice(
                    ticker_id=t.id,
                    date=d,
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=volume,
                )
            )
        db.add(KeyMetric(ticker_id=t.id, observation_date=TODAY, roe=roe, pbv=pbv))

    div = next(d for d in list_detectors() if d.id == "divergence")

    def event(t: Ticker, age: int, strategy: str, *, direction="bullish", inv=90.0, key=""):
        e = SignalEvent(
            ticker_id=t.id,
            detector_id="divergence",
            detector_version=div.version,
            params_hash="p",
            dedup_key=f"{t.symbol}-{age}-{strategy}-{key}",
            signal_date=days[-1 - age],
            direction=direction,
            sub_type=strategy,
            entry_price=100.0,
            invalidation_level=inv,
            target_level=None,
            geometry={},
            context={"strategy_type": strategy},
            bucket={},
        )
        db.add(e)
        db.flush()
        db.add(SignalOutcome(event_id=e.id, horizon_bars=20, status="pending", fee_bps=0.0))

    event(tickers["AAAA"], 2, "BULLISH_CONFIRMED")
    event(tickers["BBBB"], 4, "BULLISH_CONFIRMED")
    event(tickers["BBBB"], 10, "BULLISH_CONFIRMED", key="old")  # older repeat: dropped
    event(tickers["CCCC"], 1, "BULLISH_EMERGING")  # experimental, unproven: edge scores 0
    event(tickers["DDDD"], 1, "BULLISH_CONFIRMED", inv=120.0)  # already invalidated
    event(tickers["EEEE"], 25, "BULLISH_CONFIRMED")  # past the horizon: stale

    for h, e in {5: 0.5, 10: 1.0, 20: 1.5, 60: 0.8}.items():
        _stats(db, "BULLISH_CONFIRMED", h, excess=e, ci=(0.4, 2.6) if h == 20 else (0.1, 1.0))
    _stats(db, "BULLISH_EMERGING", 20, excess=0.2, ci=(-1.0, 1.4))
    db.commit()
    return tickers


def test_confluence_ranks_live_signals(client: TestClient, market) -> None:
    r = client.get(
        "/api/v1/signals/confluence", params={"index_code": "JCI", "include_experimental": True}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["direction"] == "bullish"
    assert body["as_of"] == TODAY.isoformat()
    assert body["weights"]["edge"] == pytest.approx(0.4)
    symbols = [i["symbol"] for i in body["items"]]
    # DDDD (invalidated) and EEEE (stale) are excluded; BBBB appears once
    assert symbols == ["CCCC", "AAAA", "BBBB"]  # equal agreement: ages 1, 2, 4 sessions
    assert body["total"] == 3

    c, a, b = body["items"]
    assert a["components"]["edge"] == 1.0
    assert a["components"]["freshness"] == pytest.approx(1 - 2 / 20)
    assert [s["age_bars"] for s in b["signals"]] == [4]
    assert b["signals"][0]["edge_window_bars"] == 20
    assert b["signals"][0]["expectancy_pct"] == pytest.approx(0.1)  # #302: absolute expectancy
    assert b["signals"][0]["half_edge_bars"] == pytest.approx(7.5)
    # unproven bucket: edge 0, still listed
    assert c["components"]["edge"] == 0.0
    assert c["signals"][0]["edge_status"] == "unproven"
    # negative-equity P/BV is missing, not cheap; ROE still counts
    assert "pbv" in c["missing"] and "roe" not in c["missing"]
    # #233: the missing P/BV scores neutral 0.5 instead of being dropped from the mean
    roe_rank = percentile_rank([20.0, 10.0, 5.0, 15.0, 12.0, 8.0], 5.0)
    assert c["components"]["fundamentals"] == pytest.approx((roe_rank + 0.5) / 2, abs=1e-4)
    # thin name: lowest traded value in the index
    assert c["components"]["liquidity"] < a["components"]["liquidity"] == 1.0
    # #340: no score is served; one detector agrees on each
    for row in body["items"]:
        assert row["score"] is None
        assert row["score_reason"] == "ranking not validated"
        assert row["agreement_count"] == 1


def test_confluence_filters_and_paging(client: TestClient, market) -> None:
    # experimental strategies (CCCC's BULLISH_EMERGING) are hidden by default
    default = client.get("/api/v1/signals/confluence").json()
    assert [i["symbol"] for i in default["items"]] == ["AAAA", "BBBB"]

    r = client.get(
        "/api/v1/signals/confluence",
        params={
            "include_experimental": True,
            "min_traded_value": 50_000_000,
            "limit": 1,
            "offset": 1,
        },
    )
    body = r.json()
    assert body["total"] == 2  # CCCC's 10M median traded value is below the floor
    assert [i["symbol"] for i in body["items"]] == ["BBBB"]

    bearish = client.get("/api/v1/signals/confluence", params={"direction": "bearish"}).json()
    assert bearish["items"] == []

    assert (
        client.get("/api/v1/signals/confluence", params={"index_code": "NOPE"}).status_code == 404
    )
    assert client.get("/api/v1/signals/confluence", params={"direction": "up"}).status_code == 422


def test_confluence_ranks_by_agreement_then_freshness_no_edge_last(
    client: TestClient, db_session: Session, market: dict[str, Ticker]
) -> None:
    """#340: agreement_count outranks freshness; "no proven signal" rows stay last (#331)."""
    detectors = {d.id: d for d in list_detectors()}
    other = next(i for i in detectors if i != "divergence")

    def add(symbol: str, detector_id: str, strategy: str, *, direction="bullish", inv=90.0):
        ev = SignalEvent(
            ticker_id=market[symbol].id,
            detector_id=detector_id,
            detector_version=detectors[detector_id].version,
            params_hash="p",
            dedup_key=f"{symbol}-{detector_id}-{strategy}",
            signal_date=TODAY,
            direction=direction,
            sub_type=strategy,
            entry_price=100.0,
            invalidation_level=inv,
            target_level=None,
            geometry={},
            context={"strategy_type": strategy},
            bucket={},
        )
        db_session.add(ev)
        db_session.flush()
        db_session.add(
            SignalOutcome(event_id=ev.id, horizon_bars=20, status="pending", fee_bps=0.0)
        )

    add("CCCC", other, "OTHER_BULLISH")  # second agreeing detector
    add("AAAA", other, "OTHER_BEARISH", direction="bearish", inv=120.0)  # cancels AAAA's one
    add("FFFF", "divergence", "BULLISH_AGGRESSIVE")
    # no_edge at 20 bars, yet the freshest row (5-bar window, age 0)
    _stats(db_session, "BULLISH_AGGRESSIVE", 5, excess=1.0, ci=(0.1, 1.0))
    _stats(db_session, "BULLISH_AGGRESSIVE", 20, excess=-1.5, ci=(-2.5, -0.5))
    db_session.commit()

    params = {"index_code": "JCI", "include_experimental": True}
    resp = client.get("/api/v1/signals/confluence", params=params)
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [(i["symbol"], i["agreement_count"]) for i in items] == [
        ("CCCC", 2),
        ("BBBB", 1),
        ("AAAA", 0),
        ("FFFF", 0),
    ]
    assert all(i["score"] is None for i in items)
    assert [i["score_reason"] for i in items] == ["ranking not validated"] * 3 + [
        "no proven signal"
    ]
    ffff = items[3]
    assert ffff["components"]["freshness"] > items[2]["components"]["freshness"]
    assert set(ffff["components"]) == {
        "edge",
        "agreement",
        "freshness",
        "liquidity",
        "fundamentals",
    }

    # min_score is gone: sending it filters nothing
    ignored = client.get("/api/v1/signals/confluence", params={**params, "min_score": 100})
    assert ignored.json()["total"] == 4
