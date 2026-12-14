"""Tests for read-only confluence score walk-forward evaluation (#221)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, func, select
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
    _rolling_median_traded_value,
    evaluate_confluence_walkforward,
    format_json_report,
    format_markdown_report,
    generate_synthetic_confluence_dataset,
    load_confluence_eval_data,
    main,
    spearman_correlation,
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
    assert "## Within-date analysis (decision view)" in md_text
    assert "edge=1 rows only" in md_text
    assert "within_date" in parsed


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


def test_db_loader_is_read_only_and_evaluates_test_split(db_session: Session):
    """Load from PostgreSQL read-only and verify no rows are added or modified."""
    idx = Index(code="JCI", name="Jakarta Composite", yfinance_suffix=".JK")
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

    before = _counts()
    dataset = load_confluence_eval_data(db_session, index_code="JCI")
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

    assert before == after
    assert report["plan"]["is_synthetic"] is False
    assert "JCI" in report["plan"]["data_source"]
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


def _period_confounded_obs(*, within_edge: float, agreement_sign: float = 1.0) -> list[_Obs]:
    """40 weekly dates of 10 tickers where edge rows cluster on good dates.

    The date effect is +10% on even dates and -10% on odd dates; even dates hold 8 edge rows
    and odd dates 2, so the pooled edge-minus-rest gap is far larger than the within-date one.
    Agreement takes two values that move excess by ``agreement_sign`` within each date.
    """
    rng = np.random.default_rng(5)
    out: list[_Obs] = []
    for d, stamp in enumerate(pd.bdate_range("2024-01-01", periods=40, freq="W-MON")):
        n_edge = 8 if d % 2 == 0 else 2
        level = 10.0 if d % 2 == 0 else -10.0
        for k in range(10):
            edge = 1.0 if k < n_edge else 0.0
            agree = 0.5 if k % 2 == 0 else 0.25
            excess = (
                level
                + within_edge * edge
                + agreement_sign * (1.0 if agree == 0.5 else 0.0)
                + float(rng.normal(0.0, 0.2))
            )
            out.append(
                _Obs(
                    eval_date=stamp.date(),
                    symbol=f"S{k}",
                    score=60.0 * edge + 10.0 * agree + k / 100.0,
                    components={
                        "edge": edge,
                        "agreement": agree,
                        "freshness": 0.0,
                        "liquidity": k / 10.0,
                        "fundamentals": 0.5,
                    },
                    excess_pct=excess,
                )
            )
    return out


def _within(obs: list[_Obs], n_bootstrap: int = 200) -> dict:
    return evaluate_within_date(
        obs,
        components=COMPONENTS,
        n_deciles=5,
        seed=1,
        horizon=20,
        n_bootstrap=n_bootstrap,
    )


def test_within_date_removes_period_effects_from_edge_difference():
    obs = _period_confounded_obs(within_edge=0.0, agreement_sign=0.0)
    pooled = np.mean([o.excess_pct for o in obs if o.components["edge"] > 0]) - np.mean(
        [o.excess_pct for o in obs if o.components["edge"] == 0]
    )
    assert pooled > 5.0  # the date mix alone fabricates a large gap

    report = _within(obs)
    edge = report["edge_difference"]
    assert abs(edge["diff_pct"]) < 0.2
    assert abs(edge["equal_date_weight_diff_pct"]) < 0.2
    assert edge["dates_used"] == 40
    assert (edge["n_edge"], edge["n_no_edge"]) == (200, 200)
    assert abs(report["score_deciles"]["spread"]["top_minus_bottom_pct"]) < 0.3


def test_within_date_pass_rule_and_distinct_values():
    report = _within(_period_confounded_obs(within_edge=2.0))
    edge = report["edge_difference"]
    assert edge["diff_pct"] == pytest.approx(2.0, abs=0.15)
    assert edge["ci_low"] > 0.0 and edge["ci_above_zero"] is True
    assert edge["month_block_ci_low"] > 0.0

    agreement_groups = report["components"]["agreement"]["groups"]
    assert [g["value"] for g in agreement_groups] == [0.25, 0.5]
    assert report["pass_rule"]["agreement_rises"] is True
    # Constant freshness: nothing to compare, so it cannot earn weight.
    assert report["pass_rule"]["freshness_rises"] is None
    assert "agreement rises within date" in report["pass_rule"]["verdict"]

    distinct = report["distinct_values"]
    assert distinct["freshness"]["distinct_values"] == 1
    assert distinct["freshness"]["dates_all_tied"] == 40
    assert distinct["agreement"]["distinct_values"] == 2
    assert distinct["liquidity"]["median_distinct_per_date"] == 10.0

    falling = _within(_period_confounded_obs(within_edge=2.0, agreement_sign=-1.0))
    assert falling["pass_rule"]["agreement_rises"] is False
    assert "edge gate plus agreement count" in falling["pass_rule"]["verdict"]

    no_edge = _within(_period_confounded_obs(within_edge=-2.0))
    assert no_edge["pass_rule"]["verdict"].startswith("Not passed")


def test_within_date_edge_only_deciles_and_tied_scores():
    obs = _period_confounded_obs(within_edge=2.0)
    report = _within(obs)
    only = report["score_deciles_edge_only"]
    assert only["n"] == sum(1 for o in obs if o.components["edge"] > 0)
    assert min(b["value_min"] for b in only["bins"]) >= 60.0

    # Fully tied scores carry no ranking information and must not be cut into bins.
    tied = [_Obs(o.eval_date, o.symbol, 15.0, o.components, o.excess_pct) for o in obs]
    deciles = _within(tied)["score_deciles"]
    assert deciles["bins"] == []
    assert deciles["dates_without_variation"] == 40

    # Deterministic, and empty input (the default JCI view) renders.
    assert _within(obs) == report
    empty = _within([])
    assert empty["edge_difference"]["diff_pct"] is None
    assert empty["pass_rule"]["edge_ci_above_zero"] is False
    assert "Within-date analysis" in "\n".join(render_within_date_markdown(empty))
