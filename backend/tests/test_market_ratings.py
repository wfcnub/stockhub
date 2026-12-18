"""Tests for per-market, per-direction calendar-block signal ratings (#351, #352, #353)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.alerts.service import AlertFilter, select_alerts
from app.db.database import get_db
from app.evaluation.score_v2_shadow import log_shadow_scores
from app.main import app
from app.markets import market_code, market_label
from app.models import (
    DailyPrice,
    Index,
    SignalBucketStats,
    SignalEvent,
    SignalMarketRating,
    SignalOutcome,
    Ticker,
)
from app.signals.confluence import compute_confluence
from app.signals.edge import annotate_screener_rows
from app.signals.grader import ALL_BUCKET_HASH
from app.signals.market_ratings import (
    BLOCK_MONTH,
    BLOCK_QUARTER,
    LOSING,
    PROFIT_UNPROVEN,
    PROFITABLE,
    block_unit_for_horizon,
    calendar_block_index,
    calendar_block_t_ci,
    derive_market_edge_status,
    derive_profit_status,
    is_actionable,
    is_info_only,
    t_crit_975,
)
from app.signals.stats import compute_strategy_bucket_hash, rebuild_bucket_stats

# --------------------------------------------------------------------------- pure math & rules


def test_t_crit_975_matches_reference_values():
    assert t_crit_975(1) == pytest.approx(12.7062047364, rel=1e-7)
    assert t_crit_975(11) == pytest.approx(2.2009851601, rel=1e-7)
    assert t_crit_975(23) == pytest.approx(2.0686576104, rel=1e-7)
    assert t_crit_975(69) == pytest.approx(1.9949454146, rel=1e-7)
    assert t_crit_975(1000) == pytest.approx(1.9623390808, rel=1e-6)


def test_calendar_block_t_ci_matches_mirabel_formula_and_handles_gaps():
    # Adjacent blocks 0, 1, 2 with positive autocorrelation -> v0 + v1 > v0
    sums = {0: 4.0, 1: 4.0, 2: -4.0, 3: -4.0}
    counts = {0: 2, 1: 2, 2: 2, 3: 2}
    mean, lo, hi = calendar_block_t_ci(sums, counts)
    assert mean == pytest.approx(0.0)
    assert lo is not None and hi is not None

    # Same values with a calendar gap between every block -> v1 = 0, narrower than positive lag-1
    gapped_sums = {0: 4.0, 2: 4.0, 4: -4.0, 6: -4.0}
    gapped_counts = {0: 2, 2: 2, 4: 2, 6: 2}
    g_mean, g_lo, g_hi = calendar_block_t_ci(gapped_sums, gapped_counts)
    assert g_mean == pytest.approx(0.0)
    assert g_lo is not None and g_hi is not None
    # With positive adjacent correlation, adjacent CI is strictly wider than gapped CI.
    assert (hi - lo) > (g_hi - g_lo)

    # Negative lag-1 covariance must never make the CI narrower than plain v0 (max(v0+v1, v0)).
    alt_sums = {0: 4.0, 1: -4.0, 2: 4.0, 3: -4.0}
    alt_counts = {0: 2, 1: 2, 2: 2, 3: 2}
    _, a_lo, a_hi = calendar_block_t_ci(alt_sums, alt_counts)
    assert a_lo == pytest.approx(g_lo)
    assert a_hi == pytest.approx(g_hi)


def test_block_units_minimums_and_actionable_rules():
    assert block_unit_for_horizon(5) == BLOCK_MONTH
    assert block_unit_for_horizon(20) == BLOCK_MONTH
    assert block_unit_for_horizon(60) == BLOCK_QUARTER
    assert calendar_block_index(date(2025, 12, 31), BLOCK_MONTH) + 1 == calendar_block_index(
        date(2026, 1, 1), BLOCK_MONTH
    )
    assert calendar_block_index(date(2025, 12, 31), BLOCK_QUARTER) + 1 == calendar_block_index(
        date(2026, 1, 1), BLOCK_QUARTER
    )

    # Fewer than 24 months or 30 samples -> unproven
    assert (
        derive_market_edge_status(
            sample_count=50, block_count=23, block_unit=BLOCK_MONTH, ci_low=1.0, ci_high=2.0
        )
        == "unproven"
    )
    assert (
        derive_profit_status(
            sample_count=29, block_count=24, block_unit=BLOCK_MONTH, ci_low=1.0, ci_high=2.0
        )
        == PROFIT_UNPROVEN
    )
    # 24 months + 30 samples -> rated
    assert (
        derive_market_edge_status(
            sample_count=30, block_count=24, block_unit=BLOCK_MONTH, ci_low=0.1, ci_high=2.0
        )
        == "edge"
    )
    assert (
        derive_profit_status(
            sample_count=30, block_count=24, block_unit=BLOCK_MONTH, ci_low=-2.0, ci_high=-0.1
        )
        == LOSING
    )
    assert (
        derive_profit_status(
            sample_count=30, block_count=12, block_unit=BLOCK_QUARTER, ci_low=0.1, ci_high=2.0
        )
        == PROFITABLE
    )

    # 60-bar is info-only and never actionable (#351/#352)
    assert is_info_only(60) is True
    assert is_info_only(20) is False
    assert is_actionable(20, "edge", PROFITABLE) is True
    assert is_actionable(20, "edge", LOSING) is False
    assert is_actionable(60, "edge", PROFITABLE) is False


def test_market_labels():
    assert market_code("NASDAQ", "equity") == "US_EQ"
    assert market_code("NYSEARCA", "etf") == "US_ETF"
    assert market_label("US_EQ") == "US stocks"
    assert market_label("US_ETF") == "US ETFs"
    assert market_label("IDX") == "IDX"
    assert market_label(None) is None


# --------------------------------------------------------------------------- placebo test (#352)


@pytest.mark.parametrize(
    ("months", "block_months", "horizon"),
    [
        (24, 1, 20),
        (36, 3, 60),
    ],
)
def test_placebo_false_edge_rate_at_most_5_percent(months: int, block_months: int, horizon: int):
    """Random entries with a shared market shock must be rated edge in <= 5% of runs (#352)."""
    rng = np.random.default_rng(7)
    n_blocks = months // block_months
    block_len = 21 * block_months
    total_days = n_blocks * block_len
    blk_idx = np.arange(total_days) // block_len
    sims = 2000
    false_edges = 0
    for _ in range(sims):
        cum = np.concatenate([[0.0], np.cumsum(rng.normal(0.0, 1.0, total_days + horizon))])
        k = rng.poisson(rng.gamma(0.5, 3.0 / 0.5, total_days))
        s = (cum[horizon : horizon + total_days] - cum[:total_days]) * k + (
            rng.normal(0.0, 1.0, total_days) * 4.0 * np.sqrt(horizon / 20.0) * np.sqrt(k)
        )
        block_s = np.bincount(blk_idx, weights=s, minlength=n_blocks)
        block_n = np.bincount(blk_idx, weights=k, minlength=n_blocks).astype(int)
        sums = {i: float(block_s[i]) for i in range(n_blocks) if block_n[i] > 0}
        counts = {i: int(block_n[i]) for i in range(n_blocks) if block_n[i] > 0}
        _, lo, _ = calendar_block_t_ci(sums, counts)
        if lo is not None and lo > 0.0:
            false_edges += 1
    rate = false_edges / sims
    assert rate <= 0.05, f"Placebo false-edge rate {rate:.3%} exceeded 5% limit"


# --------------------------------------------------------------------------- DB integration tests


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


def _seed_prices(
    db, ticker_id: int, start: date, n_days: int, base_close: float = 100.0
) -> list[date]:
    dates: list[date] = []
    d = start
    while len(dates) < n_days:
        if d.weekday() < 5:
            dates.append(d)
        d += timedelta(days=1)
    for i, dt_day in enumerate(dates):
        px = base_close + 0.01 * i
        db.add(
            DailyPrice(
                ticker_id=ticker_id,
                date=dt_day,
                open=px,
                high=px * 1.01,
                low=px * 0.99,
                close=px,
                volume=1_000_000,
            )
        )
    db.flush()
    return dates


def test_direction_split_and_us_market_pooling(db):
    """#353: strategy winning long and losing short gets two distinct ratings;
    #351: US stocks across SP500 and NDX pool into US_EQ, ETFs stay in US_ETF."""
    sp500 = Index(code="SP500", name="S&P 500")
    ndx = Index(code="NDX", name="Nasdaq 100")
    etf_idx = Index(code="US_ETF", name="US ETFs")
    db.add_all([sp500, ndx, etf_idx])
    db.flush()

    t_sp = Ticker(
        symbol="AAPL",
        name="Apple",
        index_id=sp500.id,
        exchange="NASDAQ",
        currency="USD",
        asset_class="equity",
    )
    t_ndx = Ticker(
        symbol="SHOP",
        name="Shopify",
        index_id=ndx.id,
        exchange="NYSE",
        currency="USD",
        asset_class="equity",
    )
    t_etf = Ticker(
        symbol="SPY",
        name="SPDR",
        index_id=etf_idx.id,
        exchange="NYSEARCA",
        currency="USD",
        asset_class="etf",
    )
    db.add_all([t_sp, t_ndx, t_etf])
    db.flush()

    # ~3.5 years of daily prices so 252-bar past baseline exists for 24+ months
    dates_sp = _seed_prices(db, t_sp.id, date(2022, 1, 3), 900)
    dates_ndx = _seed_prices(db, t_ndx.id, date(2022, 1, 3), 900)
    dates_etf = _seed_prices(db, t_etf.id, date(2022, 1, 3), 900)

    # Emit 30 bullish (+4% net) and 30 bearish (-3% net) signals across 30 distinct months
    # for volatility_squeeze / release (same strategy_id, opposite directions).
    ev_num = 0
    for m_offset in range(30):
        idx_pos = 270 + m_offset * 21
        if idx_pos >= len(dates_sp):
            break
        ticker = t_sp if m_offset % 2 == 0 else t_ndx
        sig_date = dates_sp[idx_pos] if m_offset % 2 == 0 else dates_ndx[idx_pos]

        for direction, net_ret, raw_ret in [("bullish", 4.0, 4.7), ("bearish", -3.0, -2.3)]:
            ev_num += 1
            ev = SignalEvent(
                ticker_id=ticker.id,
                detector_id="volatility_squeeze",
                detector_version="1.0.0",
                params_hash="p",
                dedup_key=f"k-{ev_num}",
                signal_date=sig_date,
                direction=direction,
                sub_type="release",
                entry_price=100.0,
                context={"strategy_type": "release"},
                bucket={"sub_type": "release"},
            )
            db.add(ev)
            db.flush()
            db.add(
                SignalOutcome(
                    event_id=ev.id,
                    horizon_bars=20,
                    status="hit" if net_ret > 0 else "miss",
                    raw_return_pct=raw_ret,
                    net_return_pct=net_ret,
                    exit_return_pct=net_ret,
                    exit_bar=20,
                    fee_bps=70.0,
                    resolved_at=datetime.now(timezone.utc),
                )
            )

    # Add 1 ETF event to confirm US_ETF is kept separate from US_EQ
    ev_etf = SignalEvent(
        ticker_id=t_etf.id,
        detector_id="volatility_squeeze",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="k-etf-1",
        signal_date=dates_etf[300],
        direction="bullish",
        sub_type="release",
        entry_price=100.0,
        context={"strategy_type": "release"},
        bucket={"sub_type": "release"},
    )
    db.add(ev_etf)
    db.flush()
    db.add(
        SignalOutcome(
            event_id=ev_etf.id,
            horizon_bars=20,
            status="hit",
            raw_return_pct=5.0,
            net_return_pct=4.3,
            exit_return_pct=4.3,
            exit_bar=20,
            fee_bps=70.0,
            resolved_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    rebuild_bucket_stats(db, detector_ids=["volatility_squeeze"], n_bootstrap=100)

    bull = db.get(
        SignalMarketRating,
        ("volatility_squeeze", "1.0.0", "release", "bullish", ALL_BUCKET_HASH, 20, "US_EQ"),
    )
    bear = db.get(
        SignalMarketRating,
        ("volatility_squeeze", "1.0.0", "release", "bearish", ALL_BUCKET_HASH, 20, "US_EQ"),
    )
    etf_mr = db.get(
        SignalMarketRating,
        ("volatility_squeeze", "1.0.0", "release", "bullish", ALL_BUCKET_HASH, 20, "US_ETF"),
    )
    assert bull is not None and bear is not None and etf_mr is not None

    # US_EQ pooled SP500 + NDX (30 signals across >=24 months), US_ETF separate (1 signal)
    assert bull.sample_count == 30
    assert bull.block_count >= 24
    assert bull.edge_status == "edge"
    assert bull.profit_status == PROFITABLE
    assert bull.actionable is True
    assert bull.stock_avg_return_pct == pytest.approx(4.7)
    assert bull.week_excess_ci_low is not None

    # Bearish side gets its own losing rating, NOT carried by bullish (#353)
    assert bear.sample_count == 30
    assert bear.edge_status == "no_edge"
    assert bear.profit_status == LOSING
    assert bear.actionable is False
    # For bearish raw_return_pct = -2.3%, the stock itself rose +2.3% (#351 req 5)
    assert bear.stock_avg_return_pct == pytest.approx(2.3)

    # US_ETF stays unproven with n=1
    assert etf_mr.sample_count == 1
    assert etf_mr.edge_status == "unproven"
    assert etf_mr.actionable is False


def test_shadow_logger_never_queries_signal_market_ratings(db):
    """#342 pinning test: log_shadow_scores reads ONLY signal_bucket_stats, never
    signal_market_ratings, even when signal_market_ratings disagrees."""
    jci = Index(code="JCI", name="IDX Composite")
    db.add(jci)
    db.flush()
    t = Ticker(symbol="BBCA", name="BCA", index_id=jci.id, exchange="IDX", currency="IDR")
    db.add(t)
    db.flush()

    today = date(2026, 12, 16)
    dates = _seed_prices(db, t.id, date(2026, 10, 1), 50)
    # Ensure a bar exists on `today`
    if dates[-1] != today:
        db.add(
            DailyPrice(
                ticker_id=t.id,
                date=today,
                open=100.0,
                high=101.0,
                low=99.0,
                close=100.0,
                volume=1_000_000,
            )
        )
        db.flush()

    ev = SignalEvent(
        ticker_id=t.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="shadow-pin-1",
        signal_date=today,
        direction="bullish",
        sub_type="regular",
        entry_price=100.0,
        context={"strategy_type": "BULLISH_CONFIRMED"},
        bucket={"sub_type": "regular"},
    )
    db.add(ev)
    db.flush()
    db.add(
        SignalOutcome(
            event_id=ev.id,
            horizon_bars=20,
            status="pending",
            fee_bps=40.0,
        )
    )
    # Legacy signal_bucket_stats says EDGE; signal_market_ratings says NO_EDGE.
    db.add(
        SignalBucketStats(
            detector_id="divergence",
            detector_version="1.0.0",
            bucket_hash=compute_strategy_bucket_hash("BULLISH_CONFIRMED"),
            horizon_bars=20,
            scope="JCI",
            n=100,
            hits=60,
            misses=40,
            invalidated=0,
            pending=0,
            expectancy_pct=1.5,
            baseline_excess_pct=1.2,
            baseline_excess_ci_low=0.5,
            baseline_excess_ci_high=1.9,
            low_sample=False,
        )
    )
    db.add(
        SignalMarketRating(
            detector_id="divergence",
            detector_version="1.0.0",
            strategy_id="BULLISH_CONFIRMED",
            direction="bullish",
            bucket_key=ALL_BUCKET_HASH,
            horizon_bars=20,
            rating_market="IDX",
            sample_count=100,
            block_count=30,
            block_unit="month",
            avg_excess_return_pct=-2.0,
            excess_ci_low=-3.0,
            excess_ci_high=-1.0,
            avg_net_return_pct=-2.0,
            net_ci_low=-3.0,
            net_ci_high=-1.0,
            edge_status="no_edge",
            profit_status="losing",
            actionable=False,
        )
    )
    db.commit()

    executed_sql: list[str] = []

    def _capture(_conn, _cursor, statement, _params, _context, _executemany):
        executed_sql.append(statement.lower())

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", _capture)
    try:
        day = log_shadow_scores(db, now=datetime(2026, 12, 16, 11, 0, tzinfo=timezone.utc))
    finally:
        event.remove(engine, "before_cursor_execute", _capture)

    assert day is not None
    assert not any("signal_market_ratings" in sql for sql in executed_sql), (
        "score_v2_shadow must never query signal_market_ratings (#342)"
    )
    assert not any("signal_provisional_closes" in sql for sql in executed_sql), (
        "score_v2_shadow must never query signal_provisional_closes (#355)"
    )
    assert any("signal_bucket_stats" in sql for sql in executed_sql)


def test_api_endpoints_and_alerts_actionable_only(db, client):
    """Verify new market-rating fields on /detectors, /signals/confluence, /screener,
    /tickers/{symbol}/signals/history, /signals/{event_id}/similar, and /alerts/signals."""
    jci = Index(code="JCI", name="IDX Composite")
    db.add(jci)
    db.flush()
    t = Ticker(symbol="TLKM", name="Telkom", index_id=jci.id, exchange="IDX", currency="IDR")
    db.add(t)
    db.flush()
    dates = _seed_prices(db, t.id, date(2026, 11, 1), 25)
    sig_date = dates[-1]

    ev_bull = SignalEvent(
        ticker_id=t.id,
        detector_id="triangle",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="api-tri-bull",
        signal_date=sig_date,
        direction="bullish",
        sub_type="symmetrical",
        entry_price=100.0,
        context={"strategy_type": "BREAKOUT_BULLISH"},
        bucket={"sub_type": "symmetrical"},
    )
    ev_bear = SignalEvent(
        ticker_id=t.id,
        detector_id="triangle",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="api-tri-bear",
        signal_date=sig_date,
        direction="bearish",
        sub_type="symmetrical",
        entry_price=100.0,
        context={"strategy_type": "BREAKOUT_BEARISH"},
        bucket={"sub_type": "symmetrical"},
    )
    db.add_all([ev_bull, ev_bear])
    db.flush()
    for ev in (ev_bull, ev_bear):
        db.add(SignalOutcome(event_id=ev.id, horizon_bars=20, status="pending", fee_bps=40.0))

    db.add_all(
        [
            SignalMarketRating(
                detector_id="triangle",
                detector_version="1.0.0",
                strategy_id="BREAKOUT_BULLISH",
                direction="bullish",
                bucket_key=ALL_BUCKET_HASH,
                horizon_bars=20,
                rating_market="IDX",
                sample_count=60,
                block_count=26,
                block_unit="month",
                avg_excess_return_pct=2.5,
                excess_ci_low=0.8,
                excess_ci_high=4.2,
                avg_net_return_pct=2.0,
                net_ci_low=0.4,
                net_ci_high=3.6,
                stock_avg_return_pct=2.4,
                edge_status="edge",
                profit_status="profitable",
                actionable=True,
            ),
            SignalMarketRating(
                detector_id="triangle",
                detector_version="1.0.0",
                strategy_id="BREAKOUT_BEARISH",
                direction="bearish",
                bucket_key=ALL_BUCKET_HASH,
                horizon_bars=20,
                rating_market="IDX",
                sample_count=80,
                block_count=28,
                block_unit="month",
                avg_excess_return_pct=1.1,
                excess_ci_low=0.2,
                excess_ci_high=2.0,
                avg_net_return_pct=-0.9,
                net_ci_low=-1.5,
                net_ci_high=-0.3,
                stock_avg_return_pct=0.5,
                edge_status="edge",
                profit_status="losing",
                actionable=False,
            ),
        ]
    )
    db.commit()

    # 1. /detectors
    res = client.get("/api/v1/detectors")
    assert res.status_code == 200
    tri = next(d for d in res.json()["detectors"] if d["id"] == "triangle")
    bull_strat = next(s for s in tri["strategies"] if s["id"] == "BREAKOUT_BULLISH")
    assert len(bull_strat["market_ratings"]) == 1
    assert bull_strat["market_ratings"][0]["rating_market"] == "IDX"
    assert bull_strat["market_ratings"][0]["rating_market_label"] == "IDX"
    assert bull_strat["market_ratings"][0]["actionable"] is True

    # 2. /signals/confluence (bearish edge + losing must NOT be actionable)
    conf_bear = compute_confluence(db, direction="bearish", include_experimental=True)
    assert len(conf_bear["items"]) == 1
    item = conf_bear["items"][0]
    assert item["rating_market"] == "IDX"
    assert item["rating_market_label"] == "IDX"
    assert item["actionable"] is False
    bear_sig = next(s for s in item["signals"] if s["direction"] == "bearish")
    assert bear_sig["market_edge_status"] == "edge"
    assert bear_sig["profit_status"] == "losing"
    assert bear_sig["actionable"] is False
    assert bear_sig["stock_avg_return_pct"] == pytest.approx(0.5)

    # 3. /tickers/{symbol}/signals/history
    hist = client.get("/api/v1/tickers/TLKM/signals/history?detector_id=triangle")
    assert hist.status_code == 200
    ev_by_dir = {e["direction"]: e for e in hist.json()["events"]}
    assert ev_by_dir["bullish"]["actionable"] is True
    assert ev_by_dir["bearish"]["actionable"] is False
    assert ev_by_dir["bearish"]["profit_status"] == "losing"
    assert ev_by_dir["bearish"]["stock_avg_return_pct"] == pytest.approx(0.5)

    # 4. /signals/{event_id}/similar
    sim = client.get(f"/api/v1/signals/{ev_bear.id}/similar")
    assert sim.status_code == 200
    assert sim.json()["stats"]["market_edge_status"] == "edge"
    assert sim.json()["stats"]["profit_status"] == "losing"
    assert sim.json()["stats"]["actionable"] is False
    assert sim.json()["stats"]["rating_market_label"] == "IDX"

    # 5. screener annotation helper
    rows = [
        {
            "symbol": "TLKM",
            "exchange": "IDX",
            "asset_class": "equity",
            "state": "breakout",
            "breakout_direction": "bearish",
        }
    ]
    annotate_screener_rows(
        db,
        "triangle",
        rows,
        lambda _r: "BREAKOUT_BEARISH",
        direction_of=lambda r: r["breakout_direction"],
    )
    assert rows[0]["market_edge_status"] == "edge"
    assert rows[0]["profit_status"] == "losing"
    assert rows[0]["actionable"] is False
    assert rows[0]["stock_avg_return_pct"] == pytest.approx(0.5)

    # 6. alerts actionable_only filter (without include_experimental, even if pooled is no_edge)
    bull_bucket_hash = compute_strategy_bucket_hash("BREAKOUT_BULLISH")
    db.add(
        SignalBucketStats(
            detector_id="triangle",
            detector_version="1.0.0",
            bucket_hash=bull_bucket_hash,
            horizon_bars=20,
            scope="JCI",
            bucket={"strategy": "BREAKOUT_BULLISH"},
            n=100,
            hits=40,
            misses=60,
            invalidated=0,
            pending=0,
            baseline_excess_pct=-1.5,
            baseline_excess_ci_low=-2.5,
            baseline_excess_ci_high=-0.5,
            low_sample=False,
        )
    )
    db.commit()

    alerts_default, _ = select_alerts(
        db, after_id=0, flt=AlertFilter(include_backfill=True), limit=10
    )
    # Pooled no_edge hides ev_bull when actionable_only is off and include_experimental is off
    assert [a["event_id"] for a in alerts_default] == [ev_bear.id]

    alerts_act_default, _ = select_alerts(
        db,
        after_id=0,
        flt=AlertFilter(include_backfill=True, actionable_only=True),
        limit=10,
    )
    # actionable_only=True without include_experimental still returns ev_bull despite pooled no_edge
    assert len(alerts_act_default) == 1
    assert alerts_act_default[0]["event_id"] == ev_bull.id
    assert alerts_act_default[0]["edge_status"] == "no_edge"
    assert alerts_act_default[0]["actionable"] is True

    alerts_act_explicit_edge, _ = select_alerts(
        db,
        after_id=0,
        flt=AlertFilter(
            include_backfill=True,
            actionable_only=True,
            edge_statuses=frozenset({"edge"}),
        ),
        limit=10,
    )
    # Explicit edge_statuses still filters when actionable_only=True
    assert alerts_act_explicit_edge == []

    # 7. New 5 rating fields populated on row-level responses and null without a rating
    assert alerts_act_default[0]["market_sample_count"] == 60
    assert alerts_act_default[0]["market_avg_net_return_pct"] == pytest.approx(2.0)
    assert alerts_act_default[0]["market_avg_excess_return_pct"] == pytest.approx(2.5)
    assert alerts_act_default[0]["market_excess_ci_low"] == pytest.approx(0.8)
    assert alerts_act_default[0]["market_excess_ci_high"] == pytest.approx(4.2)

    from app.signals.market_ratings import rating_fields_dict

    empty_fields = rating_fields_dict(None, rating_market="IDX", horizon_bars=20)
    assert empty_fields["market_sample_count"] is None
    assert empty_fields["market_avg_net_return_pct"] is None
    assert empty_fields["market_avg_excess_return_pct"] is None
    assert empty_fields["market_excess_ci_low"] is None
    assert empty_fields["market_excess_ci_high"] is None


def test_detail_row_never_actionable_in_finalize() -> None:
    """Detail rows (bucket_key != 'all') always store actionable=False while keeping numbers."""
    from app.signals.market_ratings import MarketRatingAcc

    acc_all = MarketRatingAcc(block_unit=BLOCK_MONTH, track_week_clusters=False)
    acc_detail = MarketRatingAcc(block_unit=BLOCK_MONTH, track_week_clusters=False)
    for m in range(24):
        d = date(2022 + m // 12, (m % 12) + 1, 10)
        for _ in range(2):
            for acc in (acc_all, acc_detail):
                acc.add(
                    status="hit",
                    signal_date=d,
                    direction="bullish",
                    exit_return_pct=4.0,
                    raw_return_pct=4.3,
                    fee_bps=30.0,
                    base_ret=0.5,
                    week_cluster=d.strftime("%Y-W%V"),
                )

    res_all = acc_all.finalize(horizon_bars=20, n_bootstrap=0, bucket_key=ALL_BUCKET_HASH)
    res_detail = acc_detail.finalize(horizon_bars=20, n_bootstrap=0, bucket_key="detail_bucket_1")
    assert res_all["edge_status"] == "edge"
    assert res_all["profit_status"] == "profitable"
    assert res_all["actionable"] is True

    assert res_detail["edge_status"] == "edge"
    assert res_detail["profit_status"] == "profitable"
    assert res_detail["avg_net_return_pct"] == pytest.approx(res_all["avg_net_return_pct"])
    assert res_detail["avg_excess_return_pct"] == pytest.approx(res_all["avg_excess_return_pct"])
    assert res_detail["actionable"] is False


def test_similar_endpoints_use_whole_strategy_rating_only(db, client) -> None:
    """Both ticker history similar_summary and /signals/{id}/similar use bucket_key='all'."""
    from app.signals.grader import compute_bucket_hash

    idx = Index(code="JCI", name="IDX Composite")
    db.add(idx)
    db.flush()
    t = Ticker(symbol="BBCA", name="BCA", exchange="IDX", currency="IDR", index_id=idx.id)
    db.add(t)
    db.flush()

    bucket = {"pattern": "ascending", "vol": "high"}
    detail_hash = compute_bucket_hash(bucket)

    ev_a = SignalEvent(
        ticker_id=t.id,
        detector_id="triangle",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="sim-tri-a",
        signal_date=date(2025, 4, 10),
        direction="bullish",
        sub_type="BREAKOUT_BULLISH",
        entry_price=1000.0,
        bucket=bucket,
        geometry={},
        context={"strategy_type": "BREAKOUT_BULLISH"},
    )
    ev_b = SignalEvent(
        ticker_id=t.id,
        detector_id="divergence",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="sim-div-b",
        signal_date=date(2025, 4, 10),
        direction="bullish",
        sub_type="BULLISH_CONFIRMED",
        entry_price=1000.0,
        bucket=bucket,
        geometry={},
        context={"strategy_type": "BULLISH_CONFIRMED"},
    )
    db.add_all([ev_a, ev_b])
    db.flush()

    # Legacy detail bucket stats (must remain untouched on both endpoints)
    db.add_all(
        [
            SignalBucketStats(
                detector_id="triangle",
                detector_version="1.0.0",
                bucket_hash=detail_hash,
                horizon_bars=20,
                scope="JCI",
                bucket=bucket,
                n=77,
                hits=50,
                misses=27,
                invalidated=0,
                pending=0,
                win_rate=50 / 77,
                expectancy_pct=3.33,
                low_sample=False,
            ),
            SignalBucketStats(
                detector_id="divergence",
                detector_version="1.0.0",
                bucket_hash=detail_hash,
                horizon_bars=20,
                scope="JCI",
                bucket=bucket,
                n=88,
                hits=44,
                misses=44,
                invalidated=0,
                pending=0,
                win_rate=0.5,
                expectancy_pct=1.11,
                low_sample=False,
            ),
        ]
    )

    # Direction 1 (triangle): detail passes, strategy does not -> False + strategy numbers
    db.add_all(
        [
            SignalMarketRating(
                detector_id="triangle",
                detector_version="1.0.0",
                strategy_id="BREAKOUT_BULLISH",
                direction="bullish",
                bucket_key=detail_hash,
                horizon_bars=20,
                rating_market="IDX",
                bucket=bucket,
                sample_count=55,
                block_count=30,
                block_unit=BLOCK_MONTH,
                avg_excess_return_pct=4.5,
                excess_ci_low=2.0,
                excess_ci_high=7.0,
                avg_net_return_pct=5.5,
                net_ci_low=3.0,
                net_ci_high=8.0,
                stock_avg_return_pct=6.0,
                edge_status="edge",
                profit_status="profitable",
                actionable=False,
            ),
            SignalMarketRating(
                detector_id="triangle",
                detector_version="1.0.0",
                strategy_id="BREAKOUT_BULLISH",
                direction="bullish",
                bucket_key=ALL_BUCKET_HASH,
                horizon_bars=20,
                rating_market="IDX",
                bucket={},
                sample_count=410,
                block_count=60,
                block_unit=BLOCK_MONTH,
                avg_excess_return_pct=-0.4,
                excess_ci_low=-1.5,
                excess_ci_high=0.7,
                avg_net_return_pct=-1.2,
                net_ci_low=-2.4,
                net_ci_high=-0.1,
                stock_avg_return_pct=0.9,
                edge_status="unproven",
                profit_status="losing",
                actionable=False,
            ),
        ]
    )

    # Direction 2 (divergence): whole-strategy passes (edge/profitable, actionable=True),
    # detail does NOT pass (no_edge/losing, actionable=False) -> must return True + strategy numbers
    db.add_all(
        [
            SignalMarketRating(
                detector_id="divergence",
                detector_version="1.0.0",
                strategy_id="BULLISH_CONFIRMED",
                direction="bullish",
                bucket_key=detail_hash,
                horizon_bars=20,
                rating_market="IDX",
                bucket=bucket,
                sample_count=45,
                block_count=25,
                block_unit=BLOCK_MONTH,
                avg_excess_return_pct=-3.0,
                excess_ci_low=-5.0,
                excess_ci_high=-1.0,
                avg_net_return_pct=-2.5,
                net_ci_low=-4.0,
                net_ci_high=-1.0,
                stock_avg_return_pct=-1.5,
                edge_status="no_edge",
                profit_status="losing",
                actionable=False,
            ),
            SignalMarketRating(
                detector_id="divergence",
                detector_version="1.0.0",
                strategy_id="BULLISH_CONFIRMED",
                direction="bullish",
                bucket_key=ALL_BUCKET_HASH,
                horizon_bars=20,
                rating_market="IDX",
                bucket={},
                sample_count=320,
                block_count=58,
                block_unit=BLOCK_MONTH,
                avg_excess_return_pct=2.2,
                excess_ci_low=0.8,
                excess_ci_high=3.6,
                avg_net_return_pct=3.1,
                net_ci_low=1.4,
                net_ci_high=4.8,
                stock_avg_return_pct=3.8,
                edge_status="edge",
                profit_status="profitable",
                actionable=True,
            ),
        ]
    )
    db.commit()

    # Check GET /tickers/BBCA/signals/history similar_summary
    hist = client.get("/api/v1/tickers/BBCA/signals/history?horizon=20&include_pending=true")
    assert hist.status_code == 200
    sim_summary = hist.json()["similar_summary"]

    # Direction 1: detail passes, strategy does not -> actionable=False + strategy numbers
    tri_sim = sim_summary["triangle"]
    assert tri_sim["n"] == 77
    assert tri_sim["expectancy_pct"] == pytest.approx(3.33)
    assert tri_sim["matched_keys"] == bucket
    assert tri_sim["actionable"] is False
    assert tri_sim["market_edge_status"] == "unproven"
    assert tri_sim["profit_status"] == "losing"
    assert tri_sim["market_sample_count"] == 410
    assert tri_sim["market_avg_net_return_pct"] == pytest.approx(-1.2)
    assert tri_sim["market_avg_excess_return_pct"] == pytest.approx(-0.4)
    assert tri_sim["market_excess_ci_low"] == pytest.approx(-1.5)
    assert tri_sim["market_excess_ci_high"] == pytest.approx(0.7)

    # Direction 2: strategy passes, detail does not -> actionable=True + strategy numbers
    div_sim = sim_summary["divergence"]
    assert div_sim["n"] == 88
    assert div_sim["expectancy_pct"] == pytest.approx(1.11)
    assert div_sim["matched_keys"] == bucket
    assert div_sim["actionable"] is True
    assert div_sim["market_edge_status"] == "edge"
    assert div_sim["profit_status"] == "profitable"
    assert div_sim["market_sample_count"] == 320
    assert div_sim["market_avg_net_return_pct"] == pytest.approx(3.1)
    assert div_sim["market_avg_excess_return_pct"] == pytest.approx(2.2)
    assert div_sim["market_excess_ci_low"] == pytest.approx(0.8)
    assert div_sim["market_excess_ci_high"] == pytest.approx(3.6)

    # Check GET /signals/{event_id}/similar for both events
    sim_a = client.get(f"/api/v1/signals/{ev_a.id}/similar?horizon=20&index_code=JCI")
    assert sim_a.status_code == 200
    sa = sim_a.json()["stats"]
    assert sim_a.json()["matched_keys"] == bucket
    assert sa["n"] == 77
    assert sa["expectancy_pct"] == pytest.approx(3.33)
    assert sa["actionable"] is False
    assert sa["market_edge_status"] == "unproven"
    assert sa["market_sample_count"] == 410
    assert sa["market_avg_net_return_pct"] == pytest.approx(-1.2)
    assert sa["market_excess_ci_low"] == pytest.approx(-1.5)

    sim_b = client.get(f"/api/v1/signals/{ev_b.id}/similar?horizon=20&index_code=JCI")
    assert sim_b.status_code == 200
    sb = sim_b.json()["stats"]
    assert sim_b.json()["matched_keys"] == bucket
    assert sb["n"] == 88
    assert sb["expectancy_pct"] == pytest.approx(1.11)
    assert sb["actionable"] is True
    assert sb["market_edge_status"] == "edge"
    assert sb["profit_status"] == "profitable"
    assert sb["market_sample_count"] == 320
    assert sb["market_avg_net_return_pct"] == pytest.approx(3.1)
    assert sb["market_avg_excess_return_pct"] == pytest.approx(2.2)
    assert sb["market_excess_ci_low"] == pytest.approx(0.8)
    assert sb["market_excess_ci_high"] == pytest.approx(3.6)


def test_confluence_actionable_only_endpoint(db, client) -> None:
    """actionable_only=true bypasses maturity, filters to actionable, and paginates after."""
    jci = Index(code="JCI", name="IDX Composite")
    db.add(jci)
    db.flush()

    t_aaa = Ticker(symbol="AAAA", name="Alpha", exchange="IDX", currency="IDR", index_id=jci.id)
    t_bbb = Ticker(symbol="BBBB", name="Beta", exchange="IDX", currency="IDR", index_id=jci.id)
    t_zzz = Ticker(symbol="ZZZZ", name="Zeta", exchange="IDX", currency="IDR", index_id=jci.id)
    db.add_all([t_aaa, t_bbb, t_zzz])
    db.flush()

    for t in (t_aaa, t_bbb, t_zzz):
        dates = _seed_prices(db, t.id, date(2026, 11, 1), 25)
    sig_date = dates[-1]

    # AAAA and BBBB have stable triangle signals (non-actionable) so they fill page 1
    ev_a = SignalEvent(
        ticker_id=t_aaa.id,
        detector_id="triangle",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="conf-act-a",
        signal_date=sig_date,
        direction="bullish",
        sub_type="symmetrical",
        entry_price=100.0,
        context={"strategy_type": "BREAKOUT_BULLISH"},
        bucket={},
    )
    ev_b = SignalEvent(
        ticker_id=t_bbb.id,
        detector_id="triangle",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="conf-act-b",
        signal_date=sig_date,
        direction="bullish",
        sub_type="symmetrical",
        entry_price=100.0,
        context={"strategy_type": "BREAKOUT_BULLISH"},
        bucket={},
    )
    # ZZZZ has an experimental volatility_squeeze bullish signal that IS actionable
    ev_z = SignalEvent(
        ticker_id=t_zzz.id,
        detector_id="volatility_squeeze",
        detector_version="1.0.0",
        params_hash="p",
        dedup_key="conf-act-z",
        signal_date=sig_date,
        direction="bullish",
        sub_type="release",
        entry_price=100.0,
        context={"strategy_type": "release"},
        bucket={},
    )
    db.add_all([ev_a, ev_b, ev_z])
    db.flush()
    for ev in (ev_a, ev_b, ev_z):
        db.add(SignalOutcome(event_id=ev.id, horizon_bars=20, status="pending", fee_bps=40.0))

    db.add(
        SignalMarketRating(
            detector_id="volatility_squeeze",
            detector_version="1.0.0",
            strategy_id="release",
            direction="bullish",
            bucket_key=ALL_BUCKET_HASH,
            horizon_bars=20,
            rating_market="IDX",
            sample_count=90,
            block_count=30,
            block_unit="month",
            avg_excess_return_pct=2.8,
            excess_ci_low=0.5,
            excess_ci_high=5.1,
            avg_net_return_pct=4.1,
            net_ci_low=1.8,
            net_ci_high=6.4,
            stock_avg_return_pct=4.5,
            edge_status="edge",
            profit_status="profitable",
            actionable=True,
        )
    )
    db.commit()

    # 1. Default response (actionable_only=false, include_experimental=false): unchanged, drops ZZZZ
    res_def = client.get("/api/v1/signals/confluence?direction=bullish&limit=1")
    assert res_def.status_code == 200
    body_def = res_def.json()
    assert body_def["total"] == 2
    assert [i["symbol"] for i in body_def["items"]] == ["AAAA"]

    # 2. With include_experimental=true, ZZZZ is beyond page 1 (limit=1)
    res_exp = client.get(
        "/api/v1/signals/confluence?direction=bullish&include_experimental=true&limit=1"
    )
    assert res_exp.status_code == 200
    assert res_exp.json()["total"] == 3
    assert [i["symbol"] for i in res_exp.json()["items"]] == ["AAAA"]

    # 3. With actionable_only=true and default include_experimental=false:
    #    finds experimental ZZZZ even with limit=1 and sets total=1 after filtering
    res_act = client.get(
        "/api/v1/signals/confluence?direction=bullish&actionable_only=true&limit=1"
    )
    assert res_act.status_code == 200
    body_act = res_act.json()
    assert body_act["total"] == 1
    assert len(body_act["items"]) == 1
    assert body_act["items"][0]["symbol"] == "ZZZZ"
    assert body_act["items"][0]["actionable"] is True
    assert body_act["items"][0]["signals"][0]["detector_id"] == "volatility_squeeze"
