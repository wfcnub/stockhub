"""Tests for the read-only signal evaluation module and CLI (issue #56)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.evaluation.__main__ import main as cli_main
from app.evaluation.evaluator import (
    EvalBar,
    SignalRecord,
    _measure_outcome,
    deduplicate_within_horizon,
    evaluate_signals,
    extract_divergence_signals,
    extract_triangle_breakouts,
)
from app.evaluation.loader import load_bars_from_db, load_bars_with_metadata
from app.evaluation.report import format_json_report, format_markdown_report
from app.evaluation.synthetic import generate_synthetic_dataset
from app.models import DailyPrice, Index, TechnicalIndicator, Ticker
from tests.detector_helpers import D0, make_points


def _bars_from_lows_rsis(lows: list[float], rsis: list[float]) -> list[EvalBar]:
    points = make_points(lows, rsis)
    return [
        EvalBar(
            date=p.date,
            high=p.close + 1.0,
            low=p.low,
            close=p.close,
            volume=100_000.0,
            rsi=p.rsi,
        )
        for p in points
    ]


def test_divergence_forward_return_starts_at_confirming_bar_not_p2() -> None:
    """Confirming bar (`p2 + 2`), never `p2`, is used as the entry bar for forward returns."""
    # p1 at index 5 (low=100, rsi=25), p2 at index 12 (low=90, rsi=35).
    # Confirmed at index 14 (right_count=2): lows[13]=95, lows[14]=96.
    lows = [
        120.0,
        118.0,
        116.0,
        114.0,
        112.0,  # 0..4
        100.0,  # 5 (p1)
        110.0,
        112.0,
        114.0,
        116.0,
        118.0,  # 6..10 (p1 right window >= 5)
        105.0,  # 11
        90.0,  # 12 (p2: lower low)
        95.0,
        96.0,  # 13..14 (p2 confirmed at 14, close=97)
        98.0,
        99.0,
        100.0,
        101.0,
        106.0,  # 15..19 (bar 19 is 14+5, close=107)
        108.0,
        110.0,  # 20..21
    ]
    rsis = [
        55.0,
        52.0,
        50.0,
        48.0,
        45.0,
        25.0,  # 5 (p1 RSI swing low)
        40.0,
        42.0,
        44.0,
        46.0,
        48.0,
        45.0,
        35.0,  # 12 (p2 higher RSI swing low)
        42.0,
        44.0,
        46.0,
        48.0,
        50.0,
        52.0,
        55.0,
        57.0,
        59.0,
    ]
    bars = _bars_from_lows_rsis(lows, rsis)
    signals = extract_divergence_signals("TEST.JK", bars)

    confirmed = [s for s in signals if s.category == "BULLISH_CONFIRMED"]
    assert len(confirmed) == 1
    sig = confirmed[0]
    assert sig.signal_index == 14  # p2 (12) + 2, NOT 12
    assert sig.entry_close == pytest.approx(bars[14].close)

    outcome = _measure_outcome(sig, bars, horizon=5)
    assert outcome is not None
    expected_ret = (bars[19].close - bars[14].close) / bars[14].close
    assert outcome.directional_return == pytest.approx(expected_ret)
    # p1.low = 100.0; bar 15 low = 98.0 < 100.0 -> invalidated per #72 rule
    assert outcome.invalidated is True


def test_bearish_outcome_uses_directional_return_and_upper_invalidation() -> None:
    bars = [
        EvalBar(date=D0 + timedelta(days=i), high=c + 2.0, low=c - 2.0, close=c)
        for i, c in enumerate([100.0, 98.0, 95.0, 92.0, 90.0, 88.0])
    ]
    sig = SignalRecord(
        symbol="BEAR.JK",
        family="triangle",
        category="BREAKOUT_BEARISH",
        sub_type="symmetrical",
        direction="bearish",
        signal_index=0,
        signal_date=bars[0].date,
        signal_timestamp=0,
        entry_close=100.0,
        invalidation_level=101.0,
    )
    outcome = _measure_outcome(sig, bars, horizon=5)
    assert outcome is not None
    assert outcome.directional_return == pytest.approx(0.12)
    assert outcome.mfe == pytest.approx((100.0 - 86.0) / 100.0)
    assert outcome.mae == pytest.approx((100.0 - 100.0) / 100.0)
    assert outcome.invalidated is False

    # Breaching invalidation_level on the upside marks bearish signal invalidated
    bars_breached = list(bars)
    bars_breached[2] = EvalBar(date=bars[2].date, high=103.0, low=93.0, close=95.0)
    outcome_breached = _measure_outcome(sig, bars_breached, horizon=5)
    assert outcome_breached is not None
    assert outcome_breached.invalidated is True


def test_synthetic_evaluation_is_deterministic_and_covers_all_families() -> None:
    dataset = generate_synthetic_dataset(num_tickers=8, seed=42)
    report_a = evaluate_signals(
        dataset,
        horizons=(5, 10, 20),
        seed=42,
        bootstrap_samples=100,
        data_source="synthetic",
        is_synthetic=True,
    )
    report_b = evaluate_signals(
        dataset,
        horizons=(5, 10, 20),
        seed=42,
        bootstrap_samples=100,
        data_source="synthetic",
        is_synthetic=True,
    )
    assert report_a == report_b
    assert report_a.total_signals > 0

    groups_by_name = {g.group: g for g in report_a.groups}
    for required in (
        "divergence:BULLISH_CONFIRMED",
        "divergence:BULLISH_AGGRESSIVE",
        "divergence:BULLISH_EMERGING",
        "triangle:BREAKOUT_BULLISH",
        "triangle:BREAKOUT_BEARISH",
    ):
        assert required in groups_by_name
        grp = groups_by_name[required]
        assert grp.total_signals > 0
        for h_stat in grp.horizons:
            assert h_stat.surviving_n + h_stat.invalidated_n == h_stat.n
            if h_stat.n > 0:
                assert h_stat.invalidation_rate == pytest.approx(h_stat.invalidated_n / h_stat.n)
                assert h_stat.mean_return_ci is not None
                assert h_stat.mean_return_ci[0] <= h_stat.mean_return_ci[1]
                assert h_stat.excess_mean_return_ci is not None
                assert h_stat.baseline_mean_return is not None


def test_extract_triangle_breakouts_deduplicates_formation() -> None:
    dataset = generate_synthetic_dataset(num_tickers=4, seed=42)
    for symbol, bars in dataset.items():
        signals = extract_triangle_breakouts(symbol, bars)
        # No duplicate timestamps for the same direction
        keys = [(s.signal_timestamp, s.direction, s.sub_type) for s in signals]
        assert len(keys) == len(set(keys))


def test_evaluate_signals_validates_inputs() -> None:
    with pytest.raises(ValueError, match="horizons"):
        evaluate_signals({}, horizons=())
    with pytest.raises(ValueError, match="horizons"):
        evaluate_signals({}, horizons=(0, 5))
    with pytest.raises(ValueError, match="bootstrap_samples"):
        evaluate_signals({}, bootstrap_samples=5)
    with pytest.raises(ValueError, match="cost_bps"):
        evaluate_signals({}, cost_bps=-1.0)


def test_deduplicate_within_horizon_drops_overlapping_same_ticker_signals() -> None:
    def _sig(symbol: str, idx: int) -> SignalRecord:
        d = D0 + timedelta(days=idx)
        return SignalRecord(
            symbol=symbol,
            family="divergence",
            category="BULLISH_CONFIRMED",
            sub_type="regular",
            direction="bullish",
            signal_index=idx,
            signal_date=d,
            signal_timestamp=idx,
            entry_close=100.0,
            invalidation_level=95.0,
        )

    sigs = [_sig("AAA", 10), _sig("AAA", 14), _sig("AAA", 19), _sig("AAA", 20), _sig("BBB", 12)]
    kept_10 = deduplicate_within_horizon(sigs, horizon=10)
    assert [(s.symbol, s.signal_index) for s in kept_10] == [
        ("AAA", 10),
        ("AAA", 20),
        ("BBB", 12),
    ]


def test_cost_bps_and_cluster_cis_and_dedup_in_report() -> None:
    dataset = generate_synthetic_dataset(num_tickers=8, seed=42)
    r0 = evaluate_signals(
        dataset,
        horizons=(5, 20),
        seed=42,
        bootstrap_samples=100,
        cost_bps=0.0,
        data_source="synthetic",
        is_synthetic=True,
    )
    r45 = evaluate_signals(
        dataset,
        horizons=(5, 20),
        seed=42,
        bootstrap_samples=100,
        cost_bps=45.0,
        data_source="synthetic",
        is_synthetic=True,
    )
    g0 = {g.group: g for g in r0.groups}["divergence:ALL"].horizons[0]
    g45 = {g.group: g for g in r45.groups}["divergence:ALL"].horizons[0]
    assert g0.mean_return is not None and g45.mean_return is not None
    assert g0.baseline_mean_return is not None and g45.baseline_mean_return is not None
    assert g45.mean_return == pytest.approx(g0.mean_return - 0.0045)
    assert g45.baseline_mean_return == pytest.approx(g0.baseline_mean_return - 0.0045)
    assert g45.hit_rate is not None and g0.hit_rate is not None
    assert g45.hit_rate <= g0.hit_rate

    # Both ticker-cluster and week-cluster CIs are populated and ordered
    assert g0.n_ticker_clusters >= 2
    assert g0.n_week_clusters >= 2
    assert g0.excess_mean_return_ci_ticker is not None
    assert g0.excess_mean_return_ci_week is not None
    assert g0.excess_mean_return_ci_ticker[0] <= g0.excess_mean_return_ci_ticker[1]
    assert g0.excess_mean_return_ci_week[0] <= g0.excess_mean_return_ci_week[1]

    # Dedup groups have <= N compared to raw groups at each horizon
    raw_all = {g.group: g for g in r0.groups}["divergence:ALL"]
    dedup_all = {g.group: g for g in r0.dedup_groups}["divergence:ALL"]
    for raw_h, dedup_h in zip(raw_all.horizons, dedup_all.horizons):
        assert dedup_h.n <= raw_h.n


def test_survivorship_summary_with_and_without_inactive_bars() -> None:
    dataset = generate_synthetic_dataset(num_tickers=4, seed=42)
    symbols = sorted(dataset.keys())

    # Case 1: all loaded tickers are active; 27 inactive tickers have no price bars
    r_no_bars = evaluate_signals(
        dataset,
        horizons=(5,),
        seed=42,
        bootstrap_samples=50,
        active_symbols=set(symbols),
        inactive_without_bars=27,
    )
    assert r_no_bars.survivorship is not None
    assert r_no_bars.survivorship.inactive_tickers_with_bars == 0
    assert r_no_bars.survivorship.inactive_tickers_without_bars == 27
    assert r_no_bars.survivorship.deltas == ()
    assert "identical" in r_no_bars.survivorship.note
    md_no_bars = format_markdown_report(r_no_bars)
    assert "Survivorship Check (`--include-inactive`)" in md_no_bars

    # Case 2: one loaded ticker is inactive -> deltas table is populated
    r_with_bars = evaluate_signals(
        dataset,
        horizons=(5,),
        seed=42,
        bootstrap_samples=50,
        active_symbols=set(symbols[:-1]),
        inactive_without_bars=3,
    )
    assert r_with_bars.survivorship is not None
    assert r_with_bars.survivorship.inactive_tickers_with_bars == 1
    assert len(r_with_bars.survivorship.deltas) > 0
    md_with_bars = format_markdown_report(r_with_bars)
    assert "Signal Delta" in md_with_bars


def test_report_formatters_and_cli_synthetic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dataset = generate_synthetic_dataset(num_tickers=4, seed=7)
    report = evaluate_signals(
        dataset,
        horizons=(5, 10),
        seed=7,
        bootstrap_samples=50,
        data_source="synthetic",
        is_synthetic=True,
    )
    md = format_markdown_report(report)
    assert "# StockHub Signal Evaluation Report" in md
    assert "SYNTHETIC DATA" in md
    assert "## 2) Per-Ticker Deduplicated Within Horizon" in md
    assert "## 3) Invalidation Impact (Diagnostic)" in md

    parsed = json.loads(format_json_report(report))
    assert parsed["is_synthetic"] is True
    assert parsed["seed"] == 7
    assert parsed["horizons"] == [5, 10]

    out_file = tmp_path / "eval.json"
    rc = cli_main(
        [
            "--synthetic",
            "--synthetic-tickers",
            "4",
            "--horizons",
            "5,10",
            "--seed",
            "7",
            "--bootstrap",
            "50",
            "--format",
            "json",
            "--output",
            str(out_file),
        ]
    )
    assert rc == 0
    assert json.loads(out_file.read_text(encoding="utf-8"))["seed"] == 7

    rc_md = cli_main(
        [
            "--synthetic",
            "--synthetic-tickers",
            "4",
            "--horizons",
            "5",
            "--seed",
            "7",
            "--bootstrap",
            "50",
        ]
    )
    assert rc_md == 0
    captured = capsys.readouterr()
    assert "# StockHub Signal Evaluation Report" in captured.out


def test_load_bars_from_db_is_read_only(migrated_url: str) -> None:
    """Loader reads prices + RSI(14) and enforces SET TRANSACTION READ ONLY on PostgreSQL."""
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as db_session:
            idx = Index(code="EVALTEST", name="Eval Test Index")
            db_session.add(idx)
            db_session.flush()

            ticker = Ticker(symbol="EVAL", name="Eval Corp", index_id=idx.id, is_active=True)
            db_session.add(ticker)
            db_session.flush()

            for i in range(5):
                day = date(2025, 2, 1) + timedelta(days=i)
                db_session.add(
                    DailyPrice(
                        ticker_id=ticker.id,
                        date=day,
                        open=100.0 + i,
                        high=102.0 + i,
                        low=98.0 + i,
                        close=101.0 + i,
                        volume=10_000,
                    )
                )
                db_session.add(
                    TechnicalIndicator(
                        ticker_id=ticker.id,
                        date=day,
                        indicator_type="rsi",
                        window_period=14,
                        value=40.0 + i,
                    )
                )
            db_session.commit()

        with Session(engine) as read_session:
            bars_by_symbol = load_bars_from_db(read_session, index_code="EVALTEST")
            assert list(bars_by_symbol.keys()) == ["EVAL"]
            bars = bars_by_symbol["EVAL"]
            assert len(bars) == 5
            assert bars[0].close == pytest.approx(101.0)
            assert bars[0].rsi == pytest.approx(40.0)

            # Confirm the transaction is genuinely READ ONLY on PostgreSQL
            with pytest.raises(DBAPIError):
                read_session.execute(
                    text("INSERT INTO indexes (code, name) VALUES ('BAD', 'Should Fail')")
                )
            read_session.rollback()

        # Trailing .JK (or index yfinance_suffix) is stripped to match bare DB symbols (#119)
        with Session(engine) as read_session:
            matched_bare = load_bars_from_db(read_session, symbols=["EVAL"])
            assert list(matched_bare.keys()) == ["EVAL"]
            read_session.rollback()

        with Session(engine) as read_session:
            matched_suffixed = load_bars_from_db(read_session, symbols=["eval.jk"])
            assert list(matched_suffixed.keys()) == ["EVAL"]
            read_session.rollback()

        with Session(engine) as read_session:
            meta = load_bars_with_metadata(read_session, index_code="EVALTEST", active_only=False)
            assert meta.active_symbols == {"EVAL"}
            assert meta.inactive_with_bars == 0
            assert meta.inactive_without_bars == 0
            read_session.rollback()
    finally:
        engine.dispose()


def test_cli_exits_nonzero_when_symbols_match_nothing(
    migrated_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI exits non-zero with a clear stderr message when --symbols matches no tickers (#119)."""
    from sqlalchemy.orm import sessionmaker

    import app.db.database as db_module

    engine = create_engine(migrated_url)
    try:
        monkeypatch.setattr(db_module, "SessionLocal", sessionmaker(bind=engine))
        rc = cli_main(["--symbols", "MISSING.JK"])
        assert rc == 2
        captured = capsys.readouterr()
        assert "no tickers with price data matched --symbols" in captured.err
    finally:
        engine.dispose()
