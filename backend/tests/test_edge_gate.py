"""Edge gate (#186): edge | no_edge | unproven from the baseline-excess bootstrap CI."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import SignalBucketStats
from app.routers.triangles import _triangle_strategy
from app.signals.edge import (
    EDGE,
    NO_EDGE,
    UNPROVEN,
    annotate_screener_rows,
    derive_edge_status,
)
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.stats import (
    SCOPE_ALL,
    PastBaseline,
    _aggregate_group,
    _OutcomeRow,
    compute_strategy_bucket_hash,
)

# --------------------------------------------------------------------------- unit


@pytest.mark.parametrize(
    ("low_sample", "ci_low", "ci_high", "expected"),
    [
        (False, 0.1, 2.0, EDGE),
        (False, -3.0, -0.2, NO_EDGE),
        (False, -1.0, 1.0, UNPROVEN),
        (False, 0.0, 1.0, UNPROVEN),  # boundary: CI low must be strictly > 0
        (False, -1.0, 0.0, UNPROVEN),  # boundary: CI high must be strictly < 0
        (True, 0.5, 2.0, UNPROVEN),  # low_sample suppresses edge
        (True, -3.0, -0.5, UNPROVEN),  # low_sample suppresses no_edge
        (False, None, None, UNPROVEN),  # stats rebuilt before #186 have no excess CI
    ],
)
def test_derive_edge_status(low_sample, ci_low, ci_high, expected):
    assert derive_edge_status(low_sample=low_sample, ci_low=ci_low, ci_high=ci_high) == expected


def _rows(excess: list[float], *, base: float = 1.0, h: int = 20) -> list[_OutcomeRow]:
    """One bullish resolved signal per (ticker, week) with exit = base - fee + excess."""
    out: list[_OutcomeRow] = []
    start = date(2025, 1, 6)
    for i, exc in enumerate(excess):
        out.append(
            _OutcomeRow(
                ticker_id=i % 5 + 1,
                symbol=f"T{i % 5}",
                index_code="JCI",
                detector_id="divergence",
                detector_version="1.0.0",
                signal_date=start + timedelta(weeks=i),
                direction="bullish",
                sub_type="regular",
                context={},
                bucket={},
                horizon_bars=h,
                status="hit" if exc > 0 else "miss",
                exit_return_pct=base - 0.4 + exc,
                fee_bps=40.0,
                mfe_pct=None,
                mae_pct=None,
            )
        )
    return out


def _baseline(base: float = 1.0, h: int = 20) -> PastBaseline:
    """Every past h-bar return of tickers 1-5 is exactly ``base`` % (geometric closes)."""
    out = PastBaseline()
    days = [date(2022, 1, 3) + timedelta(days=i) for i in range(1500)]
    closes = [100.0 * (1 + base / 100.0) ** (i / h) for i in range(1500)]
    for tid in range(1, 6):
        out.add_ticker(tid, days, closes, [h])
    return out


def test_aggregate_group_excess_ci_classifies_three_states():
    rng = np.random.default_rng(0)
    noise = rng.normal(0.0, 1.0, 60)

    pos = _aggregate_group(_rows(list(3.0 + noise)), _baseline(), n_bootstrap=500, rng=rng)
    neg = _aggregate_group(_rows(list(-3.0 + noise)), _baseline(), n_bootstrap=500, rng=rng)
    flat = _aggregate_group(
        _rows(list(noise - noise.mean())), _baseline(), n_bootstrap=500, rng=rng
    )

    for agg in (pos, neg, flat):
        assert agg["low_sample"] is False
        lo, hi = agg["baseline_excess_ci_low"], agg["baseline_excess_ci_high"]
        assert lo is not None and hi is not None and lo <= agg["baseline_excess_pct"] <= hi

    assert pos["baseline_excess_pct"] == pytest.approx(3.0 + noise.mean())
    assert pos["baseline_excess_ci_low"] > 0
    assert neg["baseline_excess_ci_high"] < 0
    assert flat["baseline_excess_ci_low"] < 0 < flat["baseline_excess_ci_high"]


def test_aggregate_group_low_sample_and_missing_baseline():
    rng = np.random.default_rng(1)
    small = _aggregate_group(_rows([5.0] * 10), _baseline(), n_bootstrap=200, rng=rng)
    assert small["low_sample"] is True

    no_base = _aggregate_group(_rows([5.0] * 40), PastBaseline(), n_bootstrap=200, rng=rng)
    assert no_base["baseline_excess_pct"] is None
    assert no_base["baseline_excess_ci_low"] is None
    assert no_base["baseline_excess_ci_high"] is None


def test_triangle_strategy_mapping():
    assert _triangle_strategy({"state": "breakout", "breakout_direction": "bullish"}) == (
        "BREAKOUT_BULLISH"
    )
    assert _triangle_strategy({"state": "breakout", "breakout_direction": "bearish"}) == (
        "BREAKOUT_BEARISH"
    )
    assert _triangle_strategy({"state": "potential", "breakout_direction": None}) is None


# ---------------------------------------------------------------------------- API


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def _client_for(db_session: Session) -> TestClient:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    return TestClient(app)


def _stat(
    detector_id: str,
    bucket_hash: str,
    *,
    ci: tuple[float, float] | None,
    low_sample: bool = False,
    horizon: int = 20,
    bucket: dict | None = None,
) -> SignalBucketStats:
    return SignalBucketStats(
        detector_id=detector_id,
        detector_version="1.0.0",
        bucket_hash=bucket_hash,
        horizon_bars=horizon,
        scope=SCOPE_ALL,
        bucket=bucket or {},
        n=10 if low_sample else 500,
        hits=5 if low_sample else 250,
        misses=5 if low_sample else 250,
        invalidated=0,
        pending=0,
        win_rate=0.5,
        expectancy_pct=0.1,
        ci_low=-0.5,
        ci_high=0.7,
        win_rate_ci_low=0.45,
        win_rate_ci_high=0.55,
        avg_mfe_pct=None,
        avg_mae_pct=None,
        invalidation_rate=0.0,
        baseline_excess_pct=None if ci is None else (ci[0] + ci[1]) / 2,
        baseline_excess_ci_low=None if ci is None else ci[0],
        baseline_excess_ci_high=None if ci is None else ci[1],
        low_sample=low_sample,
        computed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
    )


def _seed_stats(db: Session) -> None:
    h = compute_strategy_bucket_hash
    db.add_all(
        [
            # divergence: detector-level no_edge at 20d, but edge at 60d (per-horizon status)
            _stat("divergence", ALL_BUCKET_HASH, ci=(-2.0, -0.5)),
            _stat("divergence", ALL_BUCKET_HASH, ci=(0.2, 1.0), horizon=60),
            _stat("divergence", h("BULLISH_CONFIRMED"), ci=(0.3, 1.5)),
            _stat("divergence", h("BULLISH_AGGRESSIVE"), ci=(-2.5, -0.8)),
            # straddles zero
            _stat("divergence", h("BULLISH_EMERGING"), ci=(-1.0, 1.0)),
            # triangle: bullish breakout would be edge but low_sample suppresses it
            _stat("triangle", ALL_BUCKET_HASH, ci=None),
            _stat("triangle", h("BREAKOUT_BULLISH"), ci=(0.5, 2.0), low_sample=True),
            _stat("triangle", h("BREAKOUT_BEARISH"), ci=(-3.0, -1.0)),
        ]
    )
    db.commit()


def test_detectors_expose_edge_status_per_version_and_strategy(db_session: Session):
    _seed_stats(db_session)
    try:
        resp = _client_for(db_session).get("/api/v1/detectors")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    dets = {d["id"]: d for d in resp.json()["detectors"]}

    div = dets["divergence"]
    assert div["edge_status"] == NO_EDGE
    assert div["track_record"]["horizons"]["20"]["edge_status"] == NO_EDGE
    assert div["track_record"]["horizons"]["60"]["edge_status"] == EDGE
    assert div["track_record"]["horizons"]["20"]["baseline_excess_ci_low"] == -2.0
    strategies = {s["id"]: s["edge_status"] for s in div["strategies"]}
    assert strategies == {
        "BULLISH_CONFIRMED": EDGE,
        "BULLISH_AGGRESSIVE": NO_EDGE,
        "BULLISH_EMERGING": UNPROVEN,
    }

    tri = dets["triangle"]
    assert tri["edge_status"] == UNPROVEN  # rows without an excess CI
    tri_strats = {s["id"]: s["edge_status"] for s in tri["strategies"]}
    assert tri_strats == {"BREAKOUT_BULLISH": UNPROVEN, "BREAKOUT_BEARISH": NO_EDGE}


def test_detectors_without_stats_are_unproven(db_session: Session):
    try:
        resp = _client_for(db_session).get("/api/v1/detectors")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    for det in resp.json()["detectors"]:
        assert det["edge_status"] == UNPROVEN
        assert all(s["edge_status"] == UNPROVEN for s in det["strategies"])
        assert all(
            s["edge_window_bars"] is None and s["half_edge_bars"] is None for s in det["strategies"]
        )


def test_detectors_expose_decay_clock_per_strategy(db_session: Session):
    """Per-strategy edge_window_bars / half_edge_bars come from pooled ALL track_record (#221)."""
    h = compute_strategy_bucket_hash
    db_session.add_all(
        [
            # BULLISH_CONFIRMED: E(5)=1, E(10)=2, E(20)=4, E(60)=3 -> peak=20, half=2 -> 10.0
            _stat("divergence", h("BULLISH_CONFIRMED"), ci=(0.5, 1.5), horizon=5),
            _stat("divergence", h("BULLISH_CONFIRMED"), ci=(1.5, 2.5), horizon=10),
            _stat("divergence", h("BULLISH_CONFIRMED"), ci=(3.5, 4.5), horizon=20),
            _stat("divergence", h("BULLISH_CONFIRMED"), ci=(2.5, 3.5), horizon=60),
            # BULLISH_AGGRESSIVE: all non-positive -> (None, None)
            _stat("divergence", h("BULLISH_AGGRESSIVE"), ci=(-2.0, -0.5), horizon=20),
            # BULLISH_EMERGING: positive only on low_sample row -> ignored -> (None, None)
            _stat("divergence", h("BULLISH_EMERGING"), ci=(1.0, 3.0), horizon=20, low_sample=True),
            # Non-ALL scope row must not leak into /detectors decay clock
            SignalBucketStats(
                detector_id="divergence",
                detector_version="1.0.0",
                bucket_hash=h("BULLISH_AGGRESSIVE"),
                horizon_bars=60,
                scope="JCI",
                bucket={},
                n=50,
                hits=30,
                misses=20,
                invalidated=0,
                pending=0,
                win_rate=0.6,
                expectancy_pct=5.0,
                ci_low=3.0,
                ci_high=7.0,
                win_rate_ci_low=0.5,
                win_rate_ci_high=0.7,
                avg_mfe_pct=None,
                avg_mae_pct=None,
                invalidation_rate=0.0,
                baseline_excess_pct=5.0,
                baseline_excess_ci_low=3.0,
                baseline_excess_ci_high=7.0,
                low_sample=False,
                computed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
            ),
        ]
    )
    db_session.commit()

    try:
        resp = _client_for(db_session).get("/api/v1/detectors")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    div = next(d for d in resp.json()["detectors"] if d["id"] == "divergence")
    by_id = {s["id"]: s for s in div["strategies"]}

    assert by_id["BULLISH_CONFIRMED"]["edge_window_bars"] == 20
    assert by_id["BULLISH_CONFIRMED"]["half_edge_bars"] == 10.0
    assert by_id["BULLISH_AGGRESSIVE"]["edge_window_bars"] is None
    assert by_id["BULLISH_AGGRESSIVE"]["half_edge_bars"] is None
    assert by_id["BULLISH_EMERGING"]["edge_window_bars"] is None
    assert by_id["BULLISH_EMERGING"]["half_edge_bars"] is None


def test_signals_summary_exposes_edge_status(db_session: Session):
    _seed_stats(db_session)
    client = _client_for(db_session)
    try:
        r20 = client.get("/api/v1/signals/summary", params={"detector_id": "divergence"})
        r60 = client.get(
            "/api/v1/signals/summary", params={"detector_id": "divergence", "horizon": 60}
        )
        r10 = client.get(
            "/api/v1/signals/summary", params={"detector_id": "divergence", "horizon": 10}
        )
    finally:
        app.dependency_overrides.clear()
    assert r20.json()["stats"]["edge_status"] == NO_EDGE
    assert r60.json()["stats"]["edge_status"] == EDGE
    assert r10.json()["stats"]["edge_status"] == UNPROVEN  # no stats row at 10d


def test_annotate_screener_rows_all_states(db_session: Session):
    _seed_stats(db_session)
    div_rows: list[dict] = [
        {"symbol": "A", "strategy_type": "BULLISH_CONFIRMED"},
        {"symbol": "B", "strategy_type": "BULLISH_AGGRESSIVE"},
        {"symbol": "C", "strategy_type": "BULLISH_EMERGING"},
    ]
    annotate_screener_rows(db_session, "divergence", div_rows, lambda r: r.get("strategy_type"))
    assert [r["edge_status"] for r in div_rows] == [EDGE, NO_EDGE, UNPROVEN]
    # the backend never filters rows
    assert len(div_rows) == 3

    tri_rows: list[dict] = [
        {"symbol": "D", "state": "breakout", "breakout_direction": "bullish"},
        {"symbol": "E", "state": "breakout", "breakout_direction": "bearish"},
        {"symbol": "F", "state": "potential", "breakout_direction": None},
    ]
    annotate_screener_rows(db_session, "triangle", tri_rows, _triangle_strategy)
    assert [r["edge_status"] for r in tri_rows] == [UNPROVEN, NO_EDGE, UNPROVEN]


def _div_row(symbol: str, strategy: str) -> dict:
    return {
        "symbol": symbol,
        "name": None,
        "strategy_type": strategy,
        "type": "regular",
        "logic_type": "regular",
        "line_style": "dashed",
        "color_hex": "#22C55E",
        "grade": "oversold",
        "confirmation_degree": 3,
        "p1": {"timestamp": 1, "low": 950.0, "close": 960.0, "rsi_14": 25.0},
        "p2": {"timestamp": 2, "low": 940.0, "close": 955.0, "rsi_14": 31.0},
        "trough_timestamp": 2,
        "confirmation_timestamp": 3,
        "signal_timestamp": 3,
        "invalidation_level": 950.0,
        "action": "test",
        "is_invalidated": False,
    }


def _tri_row(symbol: str, state: str, direction: str | None) -> dict:
    line = {"start_timestamp": 1, "start_price": 1.0, "end_timestamp": 2, "end_price": 1.0}
    return {
        "symbol": symbol,
        "name": None,
        "triangle_type": "symmetrical",
        "state": state,
        "breakout_direction": direction,
        "line_style": "solid",
        "color_hex": "#22C55E",
        "confidence_level": "high",
        "confidence_score": 80,
        "upper_touch_count": 2,
        "lower_touch_count": 2,
        "total_touch_count": 4,
        "breakout_close_count": 2,
        "volume_ratio": 1.5,
        "upper_line": line,
        "lower_line": line,
        "formation_start_timestamp": 1,
        "apex_timestamp": 9,
        "signal_timestamp": 3,
        "invalidation_level": 1.0,
        "action": "test",
    }


def test_screener_rows_carry_edge_status_end_to_end(db_session: Session, monkeypatch):
    from app.services.divergence_detector import DivergenceDetectorService
    from app.services.triangle_detector import TriangleDetectorService

    _seed_stats(db_session)
    monkeypatch.setattr(
        DivergenceDetectorService,
        "detect_recent_market_divergences",
        lambda self, **kw: [
            _div_row("A", "BULLISH_CONFIRMED"),
            _div_row("B", "BULLISH_AGGRESSIVE"),
            _div_row("C", "BULLISH_EMERGING"),
        ],
    )
    monkeypatch.setattr(
        TriangleDetectorService,
        "detect_recent_market_triangles",
        lambda self, **kw: [
            _tri_row("D", "breakout", "bullish"),
            _tri_row("E", "breakout", "bearish"),
            _tri_row("F", "potential", None),
        ],
    )
    client = _client_for(db_session)
    try:
        div = client.get("/api/v1/screener/divergences")
        tri = client.get("/api/v1/screener/triangles")
    finally:
        app.dependency_overrides.clear()
    assert div.status_code == 200, div.text
    assert tri.status_code == 200, tri.text
    assert {r["symbol"]: r["edge_status"] for r in div.json()["results"]} == {
        "A": EDGE,
        "B": NO_EDGE,
        "C": UNPROVEN,
    }
    assert {r["symbol"]: r["edge_status"] for r in tri.json()["results"]} == {
        "D": UNPROVEN,  # low_sample
        "E": NO_EDGE,
        "F": UNPROVEN,  # potential triangles are not graded
    }
    # #324: the row carries the expectancy of the same stats row as its badge.
    assert {r["symbol"]: r["expectancy_pct"] for r in div.json()["results"]} == {
        "A": 0.1,
        "B": 0.1,
        "C": 0.1,
    }
    assert {r["symbol"]: r["expectancy_pct"] for r in tri.json()["results"]} == {
        "D": 0.1,
        "E": 0.1,
        "F": None,
    }
