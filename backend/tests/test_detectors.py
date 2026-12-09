"""Tests for pluggable signal detectors, registry, adapters, and streaming loader (#131)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.detectors import (
    DetectedSignal,
    DetectorRegistry,
    Direction,
    DivergenceDetectorPlugin,
    GradingConfig,
    MarketBar,
    TriangleDetectorPlugin,
    canonical_params_hash,
    classify_confidence_tier,
    classify_volume_tier,
    detector_metadata,
    get_detector,
    list_detectors,
    register_detector,
    stream_ticker_bars,
)
from app.evaluation.evaluator import extract_divergence_signals, extract_triangle_breakouts
from app.evaluation.synthetic import generate_synthetic_dataset
from app.models.index import Index
from app.models.indicator import TechnicalIndicator
from app.models.price import DailyPrice
from app.models.ticker import Ticker


class _DummyDetector:
    id: str = "dummy_cross"
    name: str = "Dummy cross"
    version: str = "0.1.0"
    description: str = "Synthetic test plugin"
    directions: tuple[Direction, ...] = ("bullish",)
    sub_types: tuple[str, ...] = ("cross",)
    overlay_kind: str = "markers"
    default_params: Mapping[str, Any] = {"window": 5}
    required_inputs: frozenset[str] = frozenset({"ohlcv"})
    min_bars: int = 5
    lookback_bars: int = 10
    grading_config: GradingConfig = GradingConfig()
    bucket_keys: tuple[str, ...] = ("sub_type",)

    def params_hash(self, params: Mapping[str, Any] | None = None) -> str:
        merged = dict(self.default_params)
        if params:
            merged.update(params)
        return canonical_params_hash(merged)

    def scan(
        self,
        bars: Sequence[MarketBar],
        params: Mapping[str, Any] | None = None,
        *,
        start_idx: int = 0,
    ) -> list[DetectedSignal]:
        return []


def test_default_registry_and_metadata_contract() -> None:
    ids = [d.id for d in list_detectors()]
    assert "divergence" in ids
    assert "triangle" in ids

    div = get_detector("divergence")
    tri = get_detector("triangle")
    assert isinstance(div, DivergenceDetectorPlugin)
    assert isinstance(tri, TriangleDetectorPlugin)

    div_meta = detector_metadata(div)
    assert div_meta["id"] == "divergence"
    assert div_meta["version"] == "1.0.0"
    assert div_meta["directions"] == ["bullish"]
    assert div_meta["sub_types"] == ["regular", "hidden"]
    assert div_meta["horizons"] == [5, 10, 20, 60]
    assert div_meta["default_horizon"] == 20
    assert div_meta["bucket_keys"] == ["sub_type", "grade"]
    assert div_meta["overlay_kind"] == "lines"

    tri_meta = detector_metadata(tri)
    assert tri_meta["id"] == "triangle"
    assert tri_meta["directions"] == ["bullish", "bearish"]
    assert tri_meta["bucket_keys"] == ["direction", "confidence_tier", "volume_tier"]


def test_registry_validation_rules() -> None:
    reg = DetectorRegistry()
    register_detector(_DummyDetector, registry=reg)
    assert "dummy_cross" in reg

    with pytest.raises(ValueError, match="already registered"):
        register_detector(_DummyDetector, registry=reg)

    class _TooManyBuckets(_DummyDetector):
        id = "too_many_buckets"
        bucket_keys = ("a", "b", "c", "d")

    with pytest.raises(ValueError, match="max is 3"):
        register_detector(_TooManyBuckets, registry=reg)

    class _BadVersion(_DummyDetector):
        id = "bad_version"
        version = "v1"

    with pytest.raises(ValueError, match="semver"):
        register_detector(_BadVersion, registry=reg)

    class _BadHorizon(_DummyDetector):
        id = "bad_horizon"
        grading_config = GradingConfig(horizons=(5, 10), default_horizon=20)

    with pytest.raises(ValueError, match="default_horizon"):
        register_detector(_BadHorizon, registry=reg)

    class _BadLookback(_DummyDetector):
        id = "bad_lookback"
        min_bars = 20
        lookback_bars = 10

    with pytest.raises(ValueError, match="lookback_bars"):
        register_detector(_BadLookback, registry=reg)


def test_triangle_bucket_tier_thresholds() -> None:
    assert classify_confidence_tier(75) == "high"
    assert classify_confidence_tier(90) == "high"
    assert classify_confidence_tier(74) == "mid"
    assert classify_confidence_tier(50) == "mid"
    assert classify_confidence_tier(49) == "low"

    assert classify_volume_tier(1.2) == "high"
    assert classify_volume_tier(2.0) == "high"
    assert classify_volume_tier(1.19) == "normal"
    assert classify_volume_tier(0.7) == "normal"
    assert classify_volume_tier(0.69) == "low"
    assert classify_volume_tier(None) == "unknown"


def test_adapters_match_evaluation_and_are_causal() -> None:
    dataset = generate_synthetic_dataset(num_tickers=4, seed=42)
    div_plugin = DivergenceDetectorPlugin()
    tri_plugin = TriangleDetectorPlugin()

    total_divs = 0
    total_tris = 0

    for symbol, eval_bars in dataset.items():
        market_bars = [MarketBar.from_eval_bar(b) for b in eval_bars]

        # 1. Exact parity with app/evaluation extractors
        plugin_divs = div_plugin.scan(market_bars)
        eval_divs = extract_divergence_signals(symbol, eval_bars)
        assert [
            (s.signal_date, s.sub_type, s.direction, s.entry_price, s.invalidation_level)
            for s in plugin_divs
        ] == [
            (s.signal_date, s.sub_type, s.direction, s.entry_close, s.invalidation_level)
            for s in eval_divs
        ]
        for sig in plugin_divs:
            assert set(sig.bucket.keys()) == set(div_plugin.bucket_keys)
            assert "p1" in sig.geometry and "p2" in sig.geometry
        total_divs += len(plugin_divs)

        plugin_tris = tri_plugin.scan(market_bars)
        eval_tris = extract_triangle_breakouts(symbol, eval_bars)
        assert [
            (s.signal_date, s.sub_type, s.direction, s.entry_price, s.invalidation_level)
            for s in plugin_tris
        ] == [
            (s.signal_date, s.sub_type, s.direction, s.entry_close, s.invalidation_level)
            for s in eval_tris
        ]
        for sig in plugin_tris:
            assert set(sig.bucket.keys()) == set(tri_plugin.bucket_keys)
            assert "upper_line" in sig.geometry and "lower_line" in sig.geometry
        total_tris += len(plugin_tris)

        # 2. Causality: truncating future bars does not alter earlier signals
        cutoff = len(market_bars) // 2
        div_prefix = div_plugin.scan(market_bars[:cutoff])
        assert [(s.dedup_key, s.signal_date, s.entry_price) for s in div_prefix] == [
            (s.dedup_key, s.signal_date, s.entry_price)
            for s in plugin_divs
            if s.signal_index < cutoff
        ]

        tri_prefix = tri_plugin.scan(market_bars[:cutoff])
        assert [(s.dedup_key, s.signal_date, s.entry_price) for s in tri_prefix] == [
            (s.dedup_key, s.signal_date, s.entry_price)
            for s in plugin_tris
            if s.signal_index < cutoff
        ]

        # 3. Incremental start_idx matches suffix of full scan
        div_inc = div_plugin.scan(market_bars, start_idx=cutoff)
        assert all(s.signal_index >= cutoff for s in div_inc)
        assert {s.dedup_key for s in div_inc} >= {
            s.dedup_key for s in plugin_divs if s.signal_index >= cutoff
        }

    assert total_divs > 0
    assert total_tris > 0


def test_stream_ticker_bars_filters_and_limit_bars(migrated_url: str) -> None:
    engine = create_engine(migrated_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    start = date(2025, 1, 2)
    try:
        with session_factory() as db:
            idx = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
            db.add(idx)
            db.flush()

            bbca = Ticker(symbol="BBCA", name="BCA", index_id=idx.id, is_active=True)
            dead = Ticker(symbol="DEAD", name="Suspended", index_id=idx.id, is_active=False)
            db.add_all([bbca, dead])
            db.flush()

            for i in range(10):
                d = start + timedelta(days=i)
                db.add(
                    DailyPrice(
                        ticker_id=bbca.id,
                        date=d,
                        open=9000.0 + i,
                        high=9100.0 + i,
                        low=8900.0 + i,
                        close=9050.0 + i,
                        volume=100_000 + i,
                    )
                )
                db.add(
                    TechnicalIndicator(
                        ticker_id=bbca.id,
                        date=d,
                        indicator_type="rsi",
                        window_period=14,
                        value=35.0 + i,
                    )
                )
                db.add(
                    DailyPrice(
                        ticker_id=dead.id,
                        date=d,
                        open=100.0,
                        high=105.0,
                        low=95.0,
                        close=100.0,
                        volume=10,
                    )
                )
            db.commit()

        with session_factory() as db:
            # Active only, full history with RSI
            batches = list(stream_ticker_bars(db, index_code="JCI", active_only=True))
            assert [b.symbol for b in batches] == ["BBCA"]
            assert len(batches[0].bars) == 10
            assert batches[0].bars[0].rsi_14 == 35.0
            assert batches[0].bars[-1].rsi_14 == 44.0

            # Suffix stripping + limit_bars (ascending chronological order)
            limited = list(
                stream_ticker_bars(
                    db,
                    symbols=["BBCA.JK"],
                    required_inputs={"ohlcv"},
                    limit_bars=3,
                )
            )
            assert len(limited) == 1
            assert [b.date for b in limited[0].bars] == [
                start + timedelta(days=7),
                start + timedelta(days=8),
                start + timedelta(days=9),
            ]
            assert limited[0].bars[0].rsi_14 is None

            # Include inactive
            all_batches = list(stream_ticker_bars(db, index_code="JCI", active_only=False))
            assert [b.symbol for b in all_batches] == ["BBCA", "DEAD"]
    finally:
        engine.dispose()
