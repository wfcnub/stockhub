"""Tests for read-only confluence score walk-forward evaluation (#221)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import Session

from app.detectors import get_detector, list_detectors
from app.evaluation.baseline import PastBaseline
from app.evaluation.confluence import (
    ConfluenceEvalDataset,
    ConfluenceWalkForwardConfig,
    FundamentalObs,
    HistoricalSignal,
    TickerSeries,
    _compute_dev_strategy_stats,
    _resolve_exit,
    _rolling_median_traded_value,
    evaluate_confluence_walkforward,
    format_json_report,
    format_markdown_report,
    generate_synthetic_confluence_dataset,
    load_confluence_eval_data,
    main,
    spearman_correlation,
)
from app.evaluation.holdout import (
    format_holdout_markdown,
    holdout_config,
    run_holdout_check,
)
from app.evaluation.score_v2 import (
    FRESHNESS_BINS,
    SCORE_V2_WEIGHTS,
    evaluate_score_v2,
    render_score_v2_markdown,
)
from app.evaluation.within_date import evaluate_within_date, render_within_date_markdown
from app.models import DailyPrice, Index, KeyMetric, SignalEvent, SignalOutcome, Ticker
from app.signals.confluence import COMPONENTS


def _planted_monotonic_dataset() -> ConfluenceEvalDataset:
    """Dataset where higher ROE/liquidity tickers earn strictly higher 20d excess in >=2024."""
    det = get_detector("divergence")
    detectors = {(det.id, det.version): det}
    dates = [d.date() for d in pd.bdate_range("2021-01-04", periods=1000)]
    test_start = date(2024, 1, 1)
    test_idx = next(i for i, d in enumerate(dates) if d >= test_start)

    tickers: dict[int, TickerSeries] = {}
    fundamentals: dict[int, list[FundamentalObs]] = {}
    signals: list[HistoricalSignal] = []
    eid = 1

    # 10 tickers with strictly ordered fundamentals/liquidity and planted post-2024 drift
    for rank in range(10):
        tid = rank + 1
        symbol = f"PLT{tid:02d}"
        # Flat before test_start so past baseline is ~0%; after test_start, drift scales with rank
        log_rets = np.zeros(len(dates), dtype=np.float64)
        daily_drift = (rank - 4.5) * 0.0025  # -1.125%/day .. +1.125%/day
        log_rets[test_idx:] = daily_drift
        closes = 1000.0 * np.exp(np.cumsum(log_rets))
        volumes = np.full(len(dates), float((rank + 1) * 1_000_000.0), dtype=np.float64)
        tickers[tid] = TickerSeries(
            ticker_id=tid,
            symbol=symbol,
            index_id=1,
            index_code="JCI",
            sector="Financials",
            dates=dates,
            closes=closes,
            medians_20d=_rolling_median_traded_value(closes, volumes),
        )
        fundamentals[tid] = [
            FundamentalObs(
                observation_date=dates[j],
                roe=float(5.0 + rank * 3.0),  # higher rank -> higher ROE
                pbv=float(5.0 - rank * 0.4),  # higher rank -> lower P/BV
            )
            for j in range(0, len(dates), 5)
        ]
        # Fire signals every 15 bars in the test split so all 10 tickers are live together
        for j in range(test_idx, len(dates) - 25, 15):
            signals.append(
                HistoricalSignal(
                    event_id=eid,
                    ticker_id=tid,
                    symbol=symbol,
                    index_id=1,
                    index_code="JCI",
                    detector=det,
                    strategy_id="BULLISH_CONFIRMED",
                    direction="bullish",
                    sub_type="regular",
                    signal_date=dates[j],
                    invalidation_level=1.0,  # never invalidated
                    outcomes={},
                )
            )
            eid += 1

    return ConfluenceEvalDataset(
        tickers=tickers,
        signals=signals,
        fundamentals=fundamentals,
        detectors=detectors,
        data_source="planted-monotonic",
        is_synthetic=True,
    )


def test_planted_monotonic_dataset_passes_monotonicity():
    dataset = _planted_monotonic_dataset()
    cfg = ConfluenceWalkForwardConfig(
        test_start=date(2024, 1, 1),
        direction="bullish",
        horizon=20,
        step_bars=15,
        n_deciles=5,
        n_bootstrap=100,
        seed=7,
    )
    report = evaluate_confluence_walkforward(dataset, cfg)

    assert report["summary"]["scored_observations"] > 0
    assert report["plan"]["actual_deciles"] == 5
    mono = report["monotonicity"]
    assert mono["strictly_monotonic"] is True
    assert mono["decile_spearman_rho"] == 1.0
    assert mono["top_minus_bottom_excess_pct"] > 0.0
    assert mono["positive_trend"] is True


def test_dev_calibration_has_zero_lookahead():
    """Mutating prices/outcomes on or after test_start must not change dev strategy stats."""
    ds_clean = generate_synthetic_confluence_dataset(num_tickers=12, seed=11)
    ds_corrupt = generate_synthetic_confluence_dataset(num_tickers=12, seed=11)
    test_start = date(2024, 1, 1)

    # Corrupt all prices and outcomes on/after test_start in ds_corrupt
    for ts in ds_corrupt.tickers.values():
        for i, d in enumerate(ts.dates):
            if d >= test_start:
                ts.closes[i] = 999_999.0
    corrupted_signals: list[HistoricalSignal] = []
    for sig in ds_corrupt.signals:
        if sig.signal_date >= test_start:
            corrupted_signals.append(
                HistoricalSignal(
                    event_id=sig.event_id,
                    ticker_id=sig.ticker_id,
                    symbol=sig.symbol,
                    index_id=sig.index_id,
                    index_code=sig.index_code,
                    detector=sig.detector,
                    strategy_id=sig.strategy_id,
                    direction=sig.direction,
                    sub_type=sig.sub_type,
                    signal_date=sig.signal_date,
                    invalidation_level=sig.invalidation_level,
                    outcomes={h: ("hit", 500.0, 45.0) for h in (5, 10, 20, 60)},
                )
            )
        else:
            corrupted_signals.append(sig)
    ds_corrupt.signals = corrupted_signals

    cfg = ConfluenceWalkForwardConfig(test_start=test_start, n_bootstrap=100, seed=11)

    def _stats_for(ds: ConfluenceEvalDataset):
        pb = PastBaseline()
        for tid, ts in ds.tickers.items():
            pb.add_ticker(tid, ts.dates, ts.closes.tolist(), (5, 10, 20, 60))
        return _compute_dev_strategy_stats(ds, pb, cfg)

    stats_clean, n_clean = _stats_for(ds_clean)
    stats_corrupt, n_corrupt = _stats_for(ds_corrupt)
    assert n_clean == n_corrupt
    assert stats_clean == stats_corrupt


def test_deterministic_json_and_markdown_cli(tmp_path: Path):
    out1 = tmp_path / "r1.json"
    out2 = tmp_path / "r2.json"
    md_out = tmp_path / "r.md"

    assert (
        main(
            [
                "--synthetic",
                "--synthetic-tickers",
                "10",
                "--bootstrap",
                "100",
                "--seed",
                "99",
                "--format",
                "json",
                "--output",
                str(out1),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--synthetic",
                "--synthetic-tickers",
                "10",
                "--bootstrap",
                "100",
                "--seed",
                "99",
                "--format",
                "json",
                "--output",
                str(out2),
            ]
        )
        == 0
    )
    assert out1.read_text(encoding="utf-8") == out2.read_text(encoding="utf-8")

    parsed = json.loads(out1.read_text(encoding="utf-8"))
    assert parsed["plan"]["is_synthetic"] is True
    assert parsed["summary"]["scored_observations"] > 0
    assert len(parsed["deciles"]) >= 2

    assert (
        main(
            [
                "--synthetic",
                "--synthetic-tickers",
                "10",
                "--bootstrap",
                "100",
                "--weights",
                "edge=0.5,agreement=0.2,freshness=0.1,liquidity=0.1,fundamentals=0.1",
                "--tier-slippage-bps",
                "high=15,mid=60,low=250",
                "--format",
                "markdown",
                "--output",
                str(md_out),
            ]
        )
        == 0
    )
    md_text = md_out.read_text(encoding="utf-8")
    assert "# Confluence score walk-forward report (#221)" in md_text
    assert "edge=0.5" in md_text
    assert "## Tie-broken score deciles" in md_text
    assert "## Per-component deciles (tie-broken)" in md_text
    assert "## Excess return by liquidity tier (net of market fee + tier slippage)" in md_text
    assert "high=15bps" in md_text
    assert "## Candidate score_v2 (decision view)" in md_text
    assert "## Within-date diagnostics (current score)" in md_text
    assert "edge=1 rows only" in md_text
    assert {"within_date", "score_v2"} <= set(parsed)


def test_spearman_correlation_edge_cases():
    assert spearman_correlation([1.0, 2.0, 3.0], [10.0, 20.0, 30.0]) == 1.0
    assert spearman_correlation([1.0, 2.0, 3.0], [30.0, 20.0, 10.0]) == -1.0
    assert spearman_correlation([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None
    assert spearman_correlation([1.0], [1.0]) is None


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.mark.parametrize("code", ["JCI", "US"])
def test_db_loader_is_read_only_and_evaluates_test_split(db_session: Session, code: str):
    """Load from PostgreSQL read-only and verify no rows are added or modified."""
    idx = Index(code=code, name=f"Index {code}", yfinance_suffix=".JK" if code == "JCI" else "")
    db_session.add(idx)
    db_session.flush()

    det = get_detector("divergence")
    dates = [d.date() for d in pd.bdate_range("2022-01-03", periods=650)]
    test_start = date(2024, 1, 1)
    test_i = next(i for i, d in enumerate(dates) if d >= test_start)

    rng = np.random.default_rng(123)
    for k in range(4):
        t = Ticker(
            symbol=f"TST{k}",
            name=f"Test {k}",
            index_id=idx.id,
            sector="Financials",
            is_active=True,
        )
        db_session.add(t)
        db_session.flush()

        closes = 1000.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, size=len(dates))))
        db_session.add_all(
            [
                DailyPrice(
                    ticker_id=t.id,
                    date=dates[i],
                    open=float(closes[i]),
                    high=float(closes[i] * 1.01),
                    low=float(closes[i] * 0.99),
                    close=float(closes[i]),
                    volume=int((k + 1) * 500_000),
                )
                for i in range(len(dates))
            ]
        )
        db_session.add(
            KeyMetric(
                ticker_id=t.id,
                observation_date=dates[test_i],
                roe=float(10.0 + k * 5.0),
                pbv=float(2.0 - k * 0.2),
            )
        )
        # One dev signal + one test signal
        for sig_i in (100, test_i + 5):
            ev = SignalEvent(
                ticker_id=t.id,
                detector_id=det.id,
                detector_version=det.version,
                params_hash="test",
                dedup_key=f"{t.symbol}:{dates[sig_i].isoformat()}",
                signal_date=dates[sig_i],
                direction="bullish",
                sub_type="regular",
                entry_price=float(closes[sig_i]),
                invalidation_level=1.0,
                geometry={},
                context={"grade": "confirmed"},
                bucket={"sub_type": "regular", "grade": "confirmed"},
            )
            db_session.add(ev)
            db_session.flush()
            ret = float((closes[sig_i + 20] - closes[sig_i]) / closes[sig_i] * 100.0 - 0.45)
            db_session.add(
                SignalOutcome(
                    event_id=ev.id,
                    horizon_bars=20,
                    status="hit" if ret > 0 else "miss",
                    raw_return_pct=ret + 0.45,
                    net_return_pct=ret,
                    exit_return_pct=ret,
                    exit_bar=20,
                    fee_bps=45.0,
                    resolved_at=datetime(2024, 6, 1, tzinfo=timezone.utc),
                )
            )
    db_session.commit()

    def _counts() -> tuple[int, int, int]:
        return (
            db_session.scalar(select(func.count()).select_from(SignalEvent)) or 0,
            db_session.scalar(select(func.count()).select_from(SignalOutcome)) or 0,
            db_session.scalar(select(func.count()).select_from(DailyPrice)) or 0,
        )

    symbol_off = db_session.scalars(select(Ticker.symbol).order_by(Ticker.symbol)).first()
    before = _counts()
    dataset = load_confluence_eval_data(db_session, index_code=code)
    assert all(ts.is_active for ts in dataset.tickers.values())
    db_session.execute(update(Ticker).where(Ticker.symbol == symbol_off).values(is_active=False))
    db_session.commit()
    assert len(load_confluence_eval_data(db_session, index_code=code).tickers) == 3
    dataset = load_confluence_eval_data(db_session, index_code=code, include_inactive=True)
    cfg = ConfluenceWalkForwardConfig(
        test_start=test_start,
        direction="bullish",
        horizon=20,
        step_bars=5,
        n_deciles=4,
        n_bootstrap=100,
        seed=42,
    )
    report = evaluate_confluence_walkforward(dataset, cfg)
    after = _counts()

    assert report["summary"]["inactive_tickers_in_test_window"] == 1
    other = load_confluence_eval_data(db_session, index_code="HK")
    assert other.tickers == {}
    empty = evaluate_confluence_walkforward(other, cfg)
    assert empty["score_v2"]["eligible_observations"] == 0
    assert format_markdown_report(empty)

    assert before == after
    assert report["plan"]["is_synthetic"] is False
    assert code in report["plan"]["data_source"]
    assert report["summary"]["tickers"] == 4
    assert report["summary"]["scored_observations"] > 0
    assert format_json_report(report)
    assert format_markdown_report(report)
    # Keep list_detectors imported/verified against loaded detectors
    assert len(dataset.detectors) == len(list_detectors())


def test_walkforward_skips_null_scored_all_no_edge_observations():
    """#331: tickers whose dev-calibrated signals are all no_edge are skipped cleanly."""
    det = get_detector("divergence")
    detectors = {(det.id, det.version): det}
    dates = [d.date() for d in pd.bdate_range("2021-01-04", periods=1000)]
    test_start = date(2024, 1, 1)
    test_idx = next(i for i, d in enumerate(dates) if d >= test_start)

    closes = np.full(len(dates), 1000.0, dtype=np.float64)
    volumes = np.full(len(dates), 1_000_000.0, dtype=np.float64)
    tickers = {
        1: TickerSeries(
            ticker_id=1,
            symbol="NEG1",
            index_id=1,
            index_code="JCI",
            sector="Financials",
            dates=dates,
            closes=closes,
            medians_20d=_rolling_median_traded_value(closes, volumes),
        )
    }
    signals: list[HistoricalSignal] = []
    eid = 1
    # 40 dev signals with strongly negative returns -> dev strategy is classified no_edge
    for j in range(100, test_idx - 70, 10):
        signals.append(
            HistoricalSignal(
                event_id=eid,
                ticker_id=1,
                symbol="NEG1",
                index_id=1,
                index_code="JCI",
                detector=det,
                strategy_id="BULLISH_CONFIRMED",
                direction="bullish",
                sub_type="regular",
                signal_date=dates[j],
                invalidation_level=1.0,
                outcomes={20: ("miss", -10.0, 40.0)},
            )
        )
        eid += 1
    # Test signal of that same no_edge strategy -> score_ticker returns score=None
    signals.append(
        HistoricalSignal(
            event_id=eid,
            ticker_id=1,
            symbol="NEG1",
            index_id=1,
            index_code="JCI",
            detector=det,
            strategy_id="BULLISH_CONFIRMED",
            direction="bullish",
            sub_type="regular",
            signal_date=dates[test_idx + 5],
            invalidation_level=1.0,
            outcomes={},
        )
    )

    ds = ConfluenceEvalDataset(
        tickers=tickers,
        signals=signals,
        fundamentals={},
        detectors=detectors,
        data_source="synthetic-no-edge",
        is_synthetic=True,
    )
    cfg = ConfluenceWalkForwardConfig(
        test_start=test_start,
        direction="bullish",
        horizon=20,
        step_bars=5,
        n_deciles=5,
        n_bootstrap=100,
        seed=42,
    )
    report = evaluate_confluence_walkforward(ds, cfg)
    assert report["summary"]["scored_observations"] == 0
    assert report["summary"]["null_score_observations"] > 0
    assert report["deciles"] == []
    assert report["deciles_tie_broken"] == []
    assert report["liquidity_tiers"] == []


def test_diagnostics_tie_broken_per_component_and_liquidity_tiers():
    """#221 diagnostics: tie-broken deciles, tie share, per-component deciles, liquidity tiers."""
    # Planted dataset with 10 tickers and NO fundamentals -> fundamentals coverage = 0% (skipped),
    # high liquidity tickers have positive drift and low liquidity tickers have negative drift.
    ds = _planted_monotonic_dataset()
    ds.fundamentals = {}  # force 0% fundamentals coverage to test skip rule (<= 50%)

    # Force 6 of 10 tickers to have identical liquidity (60% modal tie compression)
    for tid in range(4, 10):
        ts = ds.tickers[tid]
        ts.medians_20d = np.full_like(ts.medians_20d, 5_000_000_000.0)

    cfg_base = ConfluenceWalkForwardConfig(
        test_start=date(2024, 1, 1),
        direction="bullish",
        horizon=20,
        step_bars=15,
        n_deciles=10,
        n_bootstrap=100,
        seed=42,
        tier_slippage_bps={"high": 10.0, "mid": 50.0, "low": 200.0, "unknown": 200.0},
    )
    report = evaluate_confluence_walkforward(ds, cfg_base)

    # 1. Tie share & tie-broken deciles
    ts = report["summary"]["tie_stats"]
    assert ts["tie_share"] > 0.5
    assert ts["modal_share"] >= 0.5
    # Quantile-edge bins collapse because of ties, while tie-broken produces all 10 real bins
    assert report["plan"]["actual_deciles"] < 10
    assert report["plan"]["actual_deciles_tie_broken"] == 10
    assert len(report["deciles_tie_broken"]) == 10
    # Deterministic tie-breaking: repeating returns identical tie-broken deciles
    report_repeat = evaluate_confluence_walkforward(ds, cfg_base)
    assert report["deciles_tie_broken"] == report_repeat["deciles_tie_broken"]

    # 2. Per-component deciles
    comp = report["component_deciles"]
    assert set(comp) == {"edge", "agreement", "freshness", "liquidity", "fundamentals"}
    # edge and freshness are constant 0 here -> flagged constant, 1 bin, no fake slope
    assert comp["edge"]["is_constant"] is True
    assert comp["edge"]["actual_deciles"] == 1
    assert comp["edge"]["monotonicity"]["decile_spearman_rho"] is None
    # liquidity varies -> 10 tie-broken bins with positive slope on planted data
    assert comp["liquidity"]["is_constant"] is False
    assert comp["liquidity"]["actual_deciles"] == 10
    assert comp["liquidity"]["monotonicity"]["top_minus_bottom_excess_pct"] > 0.0
    # fundamentals coverage is 0% <= 50% -> skipped
    assert comp["fundamentals"]["skipped"] is True
    assert comp["fundamentals"]["coverage_pct"] == 0.0

    # 3. Liquidity tiers net of fee + slippage
    tiers = {r["tier"]: r for r in report["liquidity_tiers"]}
    assert "low" in tiers and "high" in tiers
    assert tiers["high"]["slippage_bps"] == 10.0
    assert tiers["low"]["slippage_bps"] == 200.0
    assert tiers["low"]["total_cost_bps"] == pytest.approx(tiers["low"]["fee_bps"] + 200.0)

    # Increasing low-tier slippage by +100 bps lowers low-tier net & excess by exactly 1.00%
    cfg_higher_slip = ConfluenceWalkForwardConfig(
        test_start=date(2024, 1, 1),
        direction="bullish",
        horizon=20,
        step_bars=15,
        n_deciles=10,
        n_bootstrap=100,
        seed=42,
        tier_slippage_bps={"high": 10.0, "mid": 50.0, "low": 300.0, "unknown": 200.0},
    )
    report2 = evaluate_confluence_walkforward(ds, cfg_higher_slip)
    tiers2 = {r["tier"]: r for r in report2["liquidity_tiers"]}
    assert tiers2["low"]["mean_net_return_pct"] == pytest.approx(
        tiers["low"]["mean_net_return_pct"] - 1.0, abs=1e-4
    )
    assert tiers2["low"]["mean_excess_pct"] == pytest.approx(
        tiers["low"]["mean_excess_pct"] - 1.0, abs=1e-4
    )
    # High tier is unaffected by low-tier slippage change
    assert tiers2["high"]["mean_excess_pct"] == tiers["high"]["mean_excess_pct"]


@dataclass(frozen=True)
class _Obs:
    eval_date: date
    symbol: str
    score: float
    components: dict[str, float]
    excess_pct: float
    index_code: str = "JCI"
    liquidity_tier: str = "high"
    early_exit: bool = False


def _period_confounded_obs(
    *, within_edge: float = 0.0, agreement_effect: float = 0.0, freshness_effect: float = 0.0
) -> list[_Obs]:
    """100 weekly dates of 12 tickers where edge rows cluster on good dates.

    The date effect is +10% on even dates and -10% on odd dates; even dates hold 9 edge rows
    and odd dates 3, so the pooled edge-minus-rest gap is far larger than the within-date one.
    Agreement is 0/7, 1/7 or 2/7 and freshness 0, 0.5, 0.75 or 1; each effect is per full term.
    """
    rng = np.random.default_rng(5)
    out: list[_Obs] = []
    for d, stamp in enumerate(pd.bdate_range("2024-01-01", periods=100, freq="W-MON")):
        n_edge = 9 if d % 2 == 0 else 3
        level = 10.0 if d % 2 == 0 else -10.0
        for k in range(12):
            edge = 1.0 if k < n_edge else 0.0
            agreeing = k % 3
            fresh = (0.0, 0.5, 0.75, 1.0)[k % 4]
            excess = (
                level
                + within_edge * edge
                + agreement_effect * agreeing / 2
                + freshness_effect * fresh
                + float(rng.normal(0.0, 0.2))
            )
            out.append(
                _Obs(
                    eval_date=stamp.date(),
                    symbol=f"S{k}",
                    score=60.0 * edge + 10.0 * agreeing + k / 100.0,
                    components={
                        "edge": edge,
                        "agreement": round(agreeing / 7, 4),
                        "freshness": fresh,
                        "liquidity": k / 12.0,
                        "fundamentals": 0.5,
                    },
                    excess_pct=excess,
                )
            )
    return out


def _within(obs: list[_Obs]) -> dict:
    return evaluate_within_date(
        obs, components=COMPONENTS, n_deciles=5, seed=1, horizon=20, n_bootstrap=200
    )


def _v2(obs: list[_Obs], min_tier: str = "mid") -> dict:
    dates = sorted({o.eval_date for o in obs})
    return evaluate_score_v2(
        obs,
        sensitivity_dates=set(dates[::4]),
        sensitivity_step_bars=20,
        min_tier=min_tier,
        able_detectors=7,
        n_deciles=5,
        seed=1,
        horizon=20,
        n_bootstrap=200,
    )


def test_within_date_removes_period_effects_from_edge_difference():
    obs = _period_confounded_obs()
    pooled = np.mean([o.excess_pct for o in obs if o.components["edge"] > 0]) - np.mean(
        [o.excess_pct for o in obs if o.components["edge"] == 0]
    )
    assert pooled > 5.0  # the date mix alone fabricates a large gap

    edge = _within(obs)["edge_difference"]
    assert abs(edge["diff_pct"]) < 0.2
    assert abs(edge["equal_date_weight_diff_pct"]) < 0.2
    assert edge["dates_used"] == 100
    assert (edge["n_edge"], edge["n_no_edge"]) == (600, 600)

    # Another index on the same dates is its own cross-section, not part of JCI's.
    shifted = [replace(o, index_code="US", excess_pct=o.excess_pct + 50.0) for o in obs]
    both = _within(obs + shifted)["edge_difference"]
    assert both["dates_used"] == 200
    assert both["diff_pct"] == pytest.approx(edge["diff_pct"], abs=1e-3)


def test_score_v2_passes_when_every_term_ranks_within_date():
    obs = _period_confounded_obs(within_edge=1.0, agreement_effect=4.0, freshness_effect=2.0)
    report = _v2(obs)
    rule = report["pass_rule"]
    assert rule["top_minus_bottom_above_zero"] and rule["slope_above_zero"]
    assert rule["passed"] is True and "only --holdout-check decides" in rule["verdict"]
    assert report["candidate"]["weights"] == SCORE_V2_WEIGHTS
    assert (report["dates_used"], report["dates_left_out"]) == (100, 0)
    # agreement 2/7 of the current score is the full A term here.
    assert report["terms"]["agreement"]["slope_pct_per_unit"] == pytest.approx(4.0, abs=0.3)
    assert [b["bin"] for b in report["terms"]["freshness_bins"]] == list(FRESHNESS_BINS)
    slope = report["candidate"]["slope"]
    assert slope["month_blocks"] > 20 and slope["week_ci_low"] is not None

    sparse = report["sensitivity_non_overlapping"]
    assert sparse["step_bars"] == 20
    assert sparse["eligible_observations"] == 25 * 12
    assert _v2(obs) == report  # deterministic
    text = "\n".join(render_score_v2_markdown(report))
    assert "Candidate score_v2" in text and "(0.5, 0.8]" in text


def test_score_v2_terms_are_report_only():
    report = _v2(_period_confounded_obs(within_edge=8.0, agreement_effect=-1.0))
    assert report["terms"]["agreement"]["ci_above_zero"] is False
    assert report["terms"]["freshness"]["ci_above_zero"] is False
    assert report["pass_rule"]["passed"] is True  # nothing is dropped or re-weighted
    assert report["candidate"]["weights"] == SCORE_V2_WEIGHTS
    assert "reweighted" not in report

    failed = _v2(_period_confounded_obs(within_edge=-2.0))["pass_rule"]
    assert failed["passed"] is False and failed["verdict"].startswith("Not passed.")


def test_score_v2_leaves_unusable_dates_out_of_every_statistic():
    obs = _period_confounded_obs(within_edge=1.0, agreement_effect=4.0, freshness_effect=2.0)
    first, second = sorted({o.eval_date for o in obs})[:2]
    # First date: only 9 rows. Second date: 12 rows with one distinct score.
    short = [o for o in obs if not (o.eval_date == first and o.symbol in {"S0", "S1", "S2"})]
    flat = {"edge": 1.0, "agreement": 0.0, "freshness": 0.0}
    mixed = [
        replace(o, components={**o.components, **flat}) if o.eval_date == second else o
        for o in short
    ]
    report = _v2(mixed)
    assert (report["dates_used"], report["dates_left_out"]) == (98, 2)
    assert report["observations_used"] == 98 * 12
    clean = _v2([o for o in obs if o.eval_date not in {first, second}])
    # Identical to never having had those dates at all.
    assert (report["terms"], report["candidate"]) == (clean["terms"], clean["candidate"])


def test_score_v2_liquidity_gate_is_configurable():
    tiers = ("high", "mid", "low", "unknown")
    obs = [replace(o, liquidity_tier=tiers[i % 4]) for i, o in enumerate(_period_confounded_obs())]
    default = _v2(obs)
    assert default["eligible_observations"] == 600
    assert default["excluded_by_liquidity_tier"] == {"low": 300, "unknown": 300}
    assert _v2(obs, "low")["eligible_observations"] == 1200
    high = _v2(obs, "high")
    assert high["eligible_observations"] == 300
    assert (high["dates_used"], high["dates_left_out"]) == (0, 100)  # 3 rows per date


def test_within_date_distinct_values_ties_and_empty_input():
    obs = _period_confounded_obs(within_edge=2.0)
    report = _within(obs)
    distinct = report["distinct_values"]
    assert distinct["agreement"]["distinct_values"] == 3
    assert distinct["liquidity"]["median_distinct_per_date"] == 12.0
    only = report["score_deciles_edge_only"]
    assert only["n"] == sum(1 for o in obs if o.components["edge"] > 0)
    assert min(b["value_min"] for b in only["bins"]) >= 60.0

    # Fully tied scores carry no ranking information and must not be cut into bins.
    tied = [replace(o, score=15.0) for o in obs]
    deciles = _within(tied)["score_deciles"]
    assert deciles["bins"] == []
    assert deciles["dates_without_variation"] == 100

    # Empty input (the default JCI view, or an index with nothing to score) renders.
    empty = _within([])
    assert empty["edge_difference"]["diff_pct"] is None
    assert "Within-date diagnostics" in "\n".join(render_within_date_markdown(empty))
    nothing = _v2([])
    assert nothing["pass_rule"]["passed"] is False
    assert "Not passed." in "\n".join(render_score_v2_markdown(nothing))


def _fake_evaluate(edge: dict[int, int], dates: dict[int, int], *, top: bool, slope: bool):
    """Stand-in for the evaluator, keyed by the split's test-start year."""
    real = _v2(_period_confounded_obs(agreement_effect=4.0))
    seen: list[ConfluenceWalkForwardConfig] = []

    def evaluate(_dataset, cfg):
        seen.append(cfg)
        year = cfg.test_start.year
        candidate = {
            **real["candidate"],
            "top_minus_bottom_above_zero": top,
            "slope_above_zero": slope,
        }
        return {
            "summary": {
                "dev_edge_strategies_in_direction": edge[year],
                "eval_dates": 150,
                "inactive_tickers_in_test_window": 4,
            },
            "score_v2": {**real, "dates_used": dates[year], "candidate": candidate},
        }

    return evaluate, seen


@pytest.mark.parametrize(
    ("edge", "dates", "top", "slope", "used", "passed"),
    [
        ({2021: 3}, {2021: 60}, True, True, "2021-01-01", True),
        ({2021: 3}, {2021: 60}, True, False, "2021-01-01", False),
        ({2021: 2, 2019: 4}, {2021: 90, 2019: 90}, True, True, "2019-01-01", True),
        ({2021: 5, 2019: 5}, {2021: 59, 2019: 90}, False, True, "2019-01-01", False),
        ({2021: 2, 2019: 2}, {2021: 90, 2019: 90}, True, True, None, False),
    ],
)
def test_holdout_check_split_selection_and_verdict(edge, dates, top, slope, used, passed):
    evaluate, seen = _fake_evaluate(edge, dates, top=top, slope=slope)
    base = ConfluenceWalkForwardConfig(direction="bearish", horizon=10, v2_min_tier="low")
    result = run_holdout_check(_planted_monotonic_dataset(), base, evaluate)

    assert result["passed"] is passed
    assert (result["split_used"] or {}).get("calibration_before") == used
    text = format_holdout_markdown(result)
    assert ("PASSED" if passed else "ranking not validated") in text
    assert "**Split used:**" in text
    assert [s["inactive_tickers"] for s in result["splits"]] == [4] * len(result["splits"])
    if used is None:
        assert result["score_v2"] is None  # thin results are never shown
    # The frozen spec overrides whatever the caller configured.
    for cfg in seen:
        assert (cfg.direction, cfg.horizon, cfg.v2_min_tier) == ("bullish", 20, "mid")
        assert cfg.include_experimental and cfg.calibration_cutoff == cfg.test_start
        assert cfg.test_end == date(2023, 12, 31)


def test_calibration_cutoff_and_test_end_bound_the_data():
    ds = generate_synthetic_confluence_dataset(num_tickers=12, seed=3)
    base = ConfluenceWalkForwardConfig(n_bootstrap=50)
    cfg = holdout_config(base, date(2023, 1, 2), date(2023, 12, 29))
    report = evaluate_confluence_walkforward(ds, cfg)
    assert report["plan"]["test_end"] == "2023-12-29"
    assert report["summary"]["purged_at_test_end"] > 0
    assert report["summary"]["scored_observations"] > 0

    # Nothing after test_end can change the result.
    for ts in ds.tickers.values():
        ts.closes[[d > date(2023, 12, 29) for d in ts.dates]] = 999_999.0
    assert evaluate_confluence_walkforward(ds, cfg) == report

    # An earlier calibration cutoff uses fewer signals.
    earlier = replace(cfg, calibration_end=date(2022, 1, 3))
    fewer = evaluate_confluence_walkforward(ds, earlier)["summary"]["dev_signals_used"]
    assert fewer < report["summary"]["dev_signals_used"]
    with pytest.raises(ValueError, match="calibration_end"):
        replace(cfg, calibration_end=date(2023, 6, 1))


def test_holdout_cli_is_one_frozen_command(tmp_path: Path):
    out = tmp_path / "holdout.md"
    assert main(["--synthetic", "--holdout-check", "--output", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    # Synthetic history starts in 2021, so both splits are too thin, which counts as failed.
    assert "none (every split too thin)" in text
    assert "FAILED" in text
    for extra in (
        ["--seed", "7"],
        ["--v2-min-tier", "low"],
        ["--index", "US"],
        ["--include-inactive"],
    ):
        with pytest.raises(SystemExit):
            main(["--synthetic", "--holdout-check", *extra])


def _calibration_dataset(direction: str, *, test_signals: bool) -> ConfluenceEvalDataset:
    """Winning ``direction`` signals on one strategy, 12 tickers x 40 weeks before 2021."""
    det = get_detector("divergence")
    dates = [d.date() for d in pd.bdate_range("2019-01-07", periods=900)]
    closes = np.full(len(dates), 100.0)
    tickers = {
        tid: TickerSeries(
            ticker_id=tid,
            symbol=f"CAL{tid}",
            index_id=1,
            index_code="JCI",
            sector=None,
            dates=dates,
            closes=closes,
            medians_20d=closes,
        )
        for tid in range(1, 13)
    }
    bars = list(range(5, 205, 5))
    if test_signals:
        bars += list(range(600, 700, 5))

    def _signal(tid: int, bar: int, side: str) -> HistoricalSignal:
        return HistoricalSignal(
            event_id=tid * 10_000 + bar,
            ticker_id=tid,
            symbol=f"CAL{tid}",
            index_id=1,
            index_code="JCI",
            detector=det,
            strategy_id="CONFIRMED",
            direction=side,
            sub_type="regular",
            signal_date=dates[bar],
            invalidation_level=None,
            outcomes={20: ("hit", 5.0 + (tid + bar) % 3, 45.0)},
        )

    def _side(tid: int, bar: int) -> str:
        if bar >= 500:
            return "bullish"
        if direction == "mostly_bearish":
            return "bullish" if (tid, bar) == (1, 5) else "bearish"
        return direction

    signals = [_signal(t, b, _side(t, b)) for t in tickers for b in bars]
    return ConfluenceEvalDataset(
        tickers=tickers,
        signals=signals,
        fundamentals={},
        detectors={(det.id, det.version): det},
        data_source="calibration",
        is_synthetic=True,
    )


@pytest.mark.parametrize(
    ("direction", "test_signals", "expected"),
    [("bullish", False, 1), ("bearish", True, 0), ("mostly_bearish", False, 1)],
)
def test_edge_strategy_count_is_pooled_edge_with_a_calibration_signal_of_the_direction(
    direction, test_signals, expected
):
    ds = _calibration_dataset(direction, test_signals=test_signals)
    cfg = holdout_config(
        ConfluenceWalkForwardConfig(n_bootstrap=50), date(2021, 1, 1), date(2023, 12, 31)
    )
    summary = evaluate_confluence_walkforward(ds, cfg)["summary"]
    assert summary["dev_edge_strategies"] == 1  # the pooled strategy has edge either way
    assert summary["dev_edge_strategies_in_direction"] == expected


def test_calibration_drops_windows_ending_on_or_after_the_cutoff():
    ds = _calibration_dataset("bullish", test_signals=False)
    dates = ds.tickers[1].dates
    last_exit = dates[200 + 20]  # the latest signal's 20-bar exit
    pb = PastBaseline()
    for tid, ts in ds.tickers.items():
        pb.add_ticker(tid, ts.dates, ts.closes.tolist(), (20,))

    def _used(cutoff: date) -> int:
        cfg = ConfluenceWalkForwardConfig(test_start=cutoff, horizons=(20,), n_bootstrap=50)
        return _compute_dev_strategy_stats(ds, pb, cfg)[1]

    assert _used(dates[200 + 21]) == len(ds.signals)
    assert _used(last_exit) == len(ds.signals) - len(ds.tickers)


_MARKET = [d.date() for d in pd.bdate_range("2023-01-02", periods=60)]


@pytest.mark.parametrize(
    ("ticker_dates", "idx_t", "test_end", "expected"),
    [
        (_MARKET, 10, None, (30, "full")),
        # Stops trading 5 bars after the eval date: exit at its last close.
        (_MARKET[:16], 10, None, (15, "early")),
        # No bar at all after the eval date.
        (_MARKET[:11], 10, None, (10, "early")),
        # The market itself lacks 20 bars: the data or the test window just ended.
        (_MARKET, 45, None, (None, "unresolved")),
        (_MARKET[:48], 45, None, (None, "unresolved")),
        (_MARKET, 10, _MARKET[25], (None, "purged")),
        (_MARKET[:16], 10, _MARKET[25], (None, "unresolved")),
        # Suspended inside the window and back only after test_end: nothing later is used.
        (_MARKET[:16] + _MARKET[50:], 10, _MARKET[40], (15, "early")),
        # A missing day is not a stop.
        (_MARKET[:20] + _MARKET[21:31], 10, None, (None, "unresolved")),
    ],
)
def test_exit_rule_separates_stopped_tickers_from_the_end_of_data(
    ticker_dates, idx_t, test_end, expected
):
    market_idx = _MARKET.index(ticker_dates[idx_t])
    assert _resolve_exit(ticker_dates, idx_t, _MARKET, market_idx, 20, test_end) == expected


def test_stopped_ticker_stays_in_and_is_reported():
    cfg = ConfluenceWalkForwardConfig(step_bars=15, n_deciles=5, n_bootstrap=50)
    before = evaluate_confluence_walkforward(_planted_monotonic_dataset(), cfg)["summary"]

    ds = _planted_monotonic_dataset()
    ts = ds.tickers[1]
    # Stops 5 bars after the first test-split signal, which is also an eval date.
    stop = next(i for i, d in enumerate(ts.dates) if d >= cfg.test_start) + 6
    ds.tickers[1] = replace(
        ts, dates=ts.dates[:stop], closes=ts.closes[:stop], medians_20d=ts.medians_20d[:stop]
    )
    report = evaluate_confluence_walkforward(ds, cfg)
    summary = report["summary"]
    assert before["early_exit_observations"] == 0
    assert summary["early_exit_observations"] == 1
    assert summary["unresolved_observations"] == before["unresolved_observations"]


def test_score_v2_reports_a_sensitivity_without_early_exits():
    obs = _period_confounded_obs(within_edge=1.0, agreement_effect=4.0, freshness_effect=2.0)
    plain = _v2(obs)
    assert plain["early_exits_used"] == 0
    assert plain["sensitivity_without_early_exits"]["score"] == plain["candidate"]

    early = [replace(o, early_exit=o.symbol == "S0", excess_pct=o.excess_pct) for o in obs]
    report = _v2(early)
    assert report["early_exits_used"] == 100
    assert report["candidate"] == plain["candidate"]  # primary keeps the rows
    assert report["sensitivity_without_early_exits"]["observations_used"] == 1100
    assert "early exits dropped" in "\n".join(render_score_v2_markdown(report))
