"""Tests for read-only confluence score walk-forward evaluation (#221)."""

from __future__ import annotations

import json
from collections.abc import Iterator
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
from app.models import DailyPrice, Index, KeyMetric, SignalEvent, SignalOutcome, Ticker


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
    assert "## Monotonicity check" in md_text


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
