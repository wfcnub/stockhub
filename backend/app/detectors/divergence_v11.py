"""Divergence v1.1.0 candidate: ATR invalidation plus optional trend and liquidity filters (#187).

Registered as a **non-default** version: the API, screeners and post-sync update keep
using v1.0.0 until Mirabel signs off on the out-of-sample results. Reach it explicitly
with ``python -m app.signals backfill --detectors divergence@1.1.0``.

Pattern detection is v1.0.0's (FV-covered ``DivergenceDetectorService`` untouched).
v1.1.0 only changes, per signal and using bars up to the signal bar:

- invalidation level = entry close - ``atr_k`` x Wilder ATR(``atr_period``)
  (v1.0.0 uses p1.low, #72); signals before ATR exists are dropped
- ``trend_filter="sma200"``: keep only signals whose close > SMA(``sma_period``)
- ``min_traded_value``: keep only signals whose trailing 20-bar median
  ``close * volume`` (as of the signal bar) is at least this value
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from typing import Any

from app.detectors.base import DetectedSignal, MarketBar, Maturity, canonical_params_hash
from app.detectors.divergence import DivergenceDetectorPlugin, _merge_config
from app.detectors.features import median_traded_value, sma_close, wilder_atr
from app.detectors.registry import register_detector

V11_EXTRA_DEFAULTS: dict[str, Any] = {
    "atr_k": 1.5,
    "atr_period": 14,
    "trend_filter": "none",  # "none" | "sma200"
    "sma_period": 200,
    "min_traded_value": None,  # IDR, trailing 20-bar median close*volume
    "traded_value_window": 20,
}
TREND_FILTERS: frozenset[str] = frozenset({"none", "sma200"})


def merge_v11_params(params: Mapping[str, Any] | None) -> dict[str, Any]:
    """Full v1.1.0 parameter set: DivergenceConfig defaults + v1.1.0 extras + overrides."""
    merged: dict[str, Any] = {**asdict(_merge_config(params)), **V11_EXTRA_DEFAULTS}
    if params:
        for key in V11_EXTRA_DEFAULTS:
            if key in params:
                merged[key] = params[key]
    if merged["trend_filter"] not in TREND_FILTERS:
        raise ValueError(f"trend_filter must be one of {sorted(TREND_FILTERS)}")
    if float(merged["atr_k"]) <= 0:
        raise ValueError("atr_k must be > 0")
    return merged


class DivergenceV11DetectorPlugin(DivergenceDetectorPlugin):
    """Candidate divergence version 1.1.0 (non-default, experimental)."""

    version: str = "1.1.0"
    description: str = (
        "Candidate v1.1.0 of the bullish RSI(14) divergence: v1.0.0 pattern detection with "
        "invalidation at entry - k x ATR(14) and optional close > SMA200 and 20-day median "
        "traded value filters, all point-in-time (#187). Not the default until signed off."
    )
    default_params: Mapping[str, Any] = merge_v11_params(None)
    required_inputs: frozenset[str] = frozenset({"ohlcv", "rsi_14"})
    lookback_bars: int = 260
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {
        "BULLISH_CONFIRMED": "experimental",
        "BULLISH_AGGRESSIVE": "experimental",
        "BULLISH_EMERGING": "experimental",
    }

    def params_hash(self, params: Mapping[str, Any] | None = None) -> str:
        return canonical_params_hash(merge_v11_params(params))

    def scan(
        self,
        bars: Sequence[MarketBar],
        params: Mapping[str, Any] | None = None,
        *,
        start_idx: int = 0,
    ) -> list[DetectedSignal]:
        cfg = merge_v11_params(params)
        p_hash = canonical_params_hash(cfg)
        base = super().scan(bars, params, start_idx=start_idx)
        if not base:
            return []

        atr = wilder_atr(bars, int(cfg["atr_period"]))
        sma = sma_close(bars, int(cfg["sma_period"])) if cfg["trend_filter"] == "sma200" else None
        min_tv = cfg["min_traded_value"]
        tv = (
            median_traded_value(bars, int(cfg["traded_value_window"]))
            if min_tv is not None
            else None
        )
        k = float(cfg["atr_k"])

        out: list[DetectedSignal] = []
        for sig in base:
            i = sig.signal_index
            atr_i = atr[i]
            if atr_i is None:
                continue
            if sma is not None:
                sma_i = sma[i]
                if sma_i is None or not bars[i].close > sma_i:
                    continue
            if tv is not None:
                tv_i = tv[i]
                if tv_i is None or tv_i < float(min_tv):
                    continue
            out.append(
                replace(
                    sig,
                    detector_version=self.version,
                    params_hash=p_hash,
                    invalidation_level=sig.entry_price - k * atr_i,
                    context={
                        **sig.context,
                        "atr_14": atr_i,
                        "atr_k": k,
                        "p1_low_invalidation": sig.invalidation_level,
                    },
                )
            )
        return out


register_detector(DivergenceV11DetectorPlugin, default=False)
