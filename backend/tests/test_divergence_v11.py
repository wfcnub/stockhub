"""Tests for divergence v1.1.0, versioned registry, causal features and walk-forward (#187)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.detectors import (
    DetectorRegistry,
    DivergenceDetectorPlugin,
    MarketBar,
    detector_versions,
    get_detector,
    list_detectors,
    register_detector,
    resolve_detector_spec,
)
from app.detectors.divergence_v11 import DivergenceV11DetectorPlugin, merge_v11_params
from app.detectors.features import median_traded_value, sma_close, true_ranges, wilder_atr
from app.detectors.loader import TickerBarsBatch
from app.evaluation.synthetic import generate_synthetic_dataset
from app.evaluation.walkforward import (
    WalkForwardConfig,
    collect_signals,
    evaluate,
    grid_configs,
    render_markdown,
)
from app.signals.__main__ import build_parser


def _bars(rows: list[tuple[float, float, float, float | None]]) -> list[MarketBar]:
    d0 = date(2024, 1, 1)
    return [
        MarketBar(date=d0 + timedelta(days=i), open=c, high=h, low=lo, close=c, volume=v)
        for i, (h, lo, c, v) in enumerate(rows)
    ]


def _synthetic_batches(n: int = 6) -> list[TickerBarsBatch]:
    ds = generate_synthetic_dataset(num_tickers=n, seed=42)
    return [
        TickerBarsBatch(i, sym, True, "JCI", [MarketBar.from_eval_bar(b) for b in bars])
        for i, (sym, bars) in enumerate(ds.items())
    ]


# --- registry -------------------------------------------------------------


def test_registry_keeps_first_version_default_and_resolves_versions() -> None:
    class _V1(DivergenceDetectorPlugin):
        pass

    class _V2(DivergenceV11DetectorPlugin):
        pass

    reg = DetectorRegistry()
    with pytest.raises(ValueError, match="no default version"):
        register_detector(_V2, registry=reg, default=False)
    register_detector(_V1, registry=reg)
    register_detector(_V2, registry=reg, default=False)
    assert reg.get("divergence").version == "1.0.0"
    assert reg.get("divergence", "1.1.0").version == "1.1.0"
    assert reg.versions("divergence") == ["1.0.0", "1.1.0"]
    assert [d.version for d in reg.list()] == ["1.0.0"]
    with pytest.raises(ValueError, match="already registered"):
        register_detector(_V2, registry=reg)
    with pytest.raises(KeyError, match="Unknown detector version"):
        reg.get("divergence", "9.9.9")
    register_detector(_V2, registry=reg, replace=True, default=True)
    assert reg.get("divergence").version == "1.1.0"


def test_default_registry_keeps_v1_0_0_as_default() -> None:
    assert get_detector("divergence").version == "1.0.0"
    assert get_detector("divergence", "1.1.0").version == "1.1.0"
    assert detector_versions("divergence") == ["1.0.0", "1.1.0"]
    assert resolve_detector_spec("divergence").version == "1.0.0"
    assert resolve_detector_spec(" divergence@1.1.0 ").version == "1.1.0"
    assert {d.id: d.version for d in list_detectors()}["divergence"] == "1.0.0"


# --- features -------------------------------------------------------------


def test_true_range_and_wilder_atr_match_hand_calculation() -> None:
    bars = _bars(
        [
            (10, 8, 9, 100),
            (11, 9, 10, 100),  # TR = max(2, 2, 0) = 2
            (12, 9, 11, 100),  # TR = max(3, 2, 1) = 3
            (15, 12, 14, 100),  # TR = max(3, 4, 1) = 4
            (14, 10, 10, 100),  # TR = max(4, 0, 4) = 4
        ]
    )
    assert true_ranges(bars) == [None, 2, 3, 4, 4]
    atr = wilder_atr(bars, period=3)
    assert atr[:3] == [None, None, None]
    assert atr[3] == pytest.approx(3.0)  # mean(2, 3, 4)
    assert atr[4] == pytest.approx((3.0 * 2 + 4) / 3)
    with pytest.raises(ValueError):
        wilder_atr(bars, period=0)


def test_sma_and_traded_value_are_causal() -> None:
    bars = _bars([(c + 1, c - 1, c, v) for c, v in [(1, 10), (2, None), (3, 30), (4, 40)]])
    assert sma_close(bars, 2) == [None, 1.5, 2.5, 3.5]
    tv = median_traded_value(bars, window=3)
    assert tv[:2] == [None, None]
    assert tv[2] == pytest.approx(50.0)  # median(1*10, 3*30); bar 1 has no volume
    assert tv[3] == pytest.approx(125.0)  # median(3*30, 4*40)
    full = _synthetic_batches(1)[0].bars
    cut = len(full) // 2
    for fn in (lambda b: wilder_atr(b), lambda b: sma_close(b, 50), median_traded_value):
        assert fn(full[:cut]) == fn(full)[:cut]


# --- v1.1.0 plugin --------------------------------------------------------


def test_v1_1_0_reuses_patterns_with_atr_invalidation() -> None:
    v10 = DivergenceDetectorPlugin()
    v11 = DivergenceV11DetectorPlugin()
    assert v11.params_hash() != v10.params_hash()
    total = 0
    for batch in _synthetic_batches():
        base = {s.dedup_key: s for s in v10.scan(batch.bars)}
        atr = wilder_atr(batch.bars)
        for sig in v11.scan(batch.bars):
            total += 1
            ref = base[sig.dedup_key]
            assert sig.detector_version == "1.1.0"
            assert sig.entry_price == ref.entry_price
            assert sig.context["p1_low_invalidation"] == ref.invalidation_level
            atr_i = atr[sig.signal_index]
            assert atr_i is not None
            assert sig.invalidation_level == pytest.approx(sig.entry_price - 1.5 * atr_i)
    assert total > 0


def test_v1_1_0_filters_and_param_validation() -> None:
    v11 = DivergenceV11DetectorPlugin()
    bars = _synthetic_batches(1)[0].bars
    assert len(v11.scan(bars, {"min_traded_value": 1e30})) == 0
    trend = v11.scan(bars, {"trend_filter": "sma200"})
    sma = sma_close(bars, 200)
    for sig in trend:
        sma_i = sma[sig.signal_index]
        assert sma_i is not None and bars[sig.signal_index].close > sma_i
    with pytest.raises(ValueError, match="trend_filter"):
        merge_v11_params({"trend_filter": "ema"})
    with pytest.raises(ValueError, match="atr_k"):
        merge_v11_params({"atr_k": 0})


# --- walk-forward ---------------------------------------------------------


def test_walkforward_config_validation_and_grid() -> None:
    cfg = WalkForwardConfig()
    assert len(grid_configs(cfg)) == 30
    with pytest.raises(ValueError, match="test_start"):
        WalkForwardConfig(dev_end=date(2024, 1, 1), test_start=date(2024, 1, 1))
    with pytest.raises(ValueError, match="select_horizon"):
        WalkForwardConfig(select_horizon=30)


def test_walkforward_end_to_end_is_purged_and_deterministic() -> None:
    batches = _synthetic_batches()
    bars0 = batches[0].bars
    mid = bars0[len(bars0) // 2].date
    cfg = WalkForwardConfig(
        dev_end=mid, test_start=mid + timedelta(days=1), min_dev_n=5, n_bootstrap=200
    )
    col = collect_signals(batches, cfg)
    report = evaluate(col, cfg)
    again = evaluate(collect_signals(batches, cfg), cfg)
    assert report == again

    # purge: every dev signal's 60-bar window ends on or before dev_end
    by_symbol = {b.symbol: b.bars for b in batches}
    for sym_id, d, period in zip(col.symbol_ids, col.signal_dates, col.period):
        bars = by_symbol[col.symbols[sym_id]]
        if period == 0:
            i = next(j for j, b in enumerate(bars) if b.date == d)
            assert bars[i + cfg.purge_bars].date <= cfg.dev_end
        else:
            assert d >= cfg.test_start

    u = report["universe"]
    assert u["dev_signals"] > 0 and u["test_signals"] > 0
    assert len(report["dev_grid"]) == 30
    assert report["selected"] is not None
    variants = {r["variant"] for r in report["test"]}
    assert len(variants) == 3 and "v1.0.0" in variants
    assert {r["strategy"] for r in report["test"]} == {
        "ALL",
        "BULLISH_CONFIRMED",
        "BULLISH_AGGRESSIVE",
        "BULLISH_EMERGING",
    }
    for r in report["test"]:
        assert r["edge_status"] in {"edge", "no_edge", "unproven"}
        if r["n"] < 30:
            assert r["edge_status"] == "unproven"
    md = render_markdown(report)
    assert "Dev grid" in md and "Recommend v1.1.0 as default" in md


def test_walkforward_with_no_eligible_config_selects_nothing() -> None:
    cfg = WalkForwardConfig(min_dev_n=10**9, n_bootstrap=50)
    report = evaluate(collect_signals(_synthetic_batches(2), cfg), cfg)
    assert report["selected"] is None
    assert report["decision"]["recommend_v1_1_0_as_default"] is False
    assert "none eligible" in render_markdown(report)


def test_cli_parses_walkforward() -> None:
    args = build_parser().parse_args(
        ["walkforward", "--index", "JCI", "--out-json", "a.json", "--seed", "7"]
    )
    assert args.command == "walkforward"
    assert args.index_code == "JCI" and args.seed == 7 and args.out_json == "a.json"
