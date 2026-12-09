"""Thin SignalDetector adapter for bullish RSI divergence (#131)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any, cast

from sqlalchemy.orm import Session

from app.detectors.base import (
    DetectedSignal,
    Direction,
    GradingConfig,
    MarketBar,
    Maturity,
    canonical_params_hash,
    date_to_unix_seconds,
)
from app.detectors.registry import register_detector
from app.services._coerce import as_float, as_int
from app.services.divergence_detector import (
    SCREENER_RECENT_BARS,
    DivergenceConfig,
    DivergenceDetectorService,
    PriceRsiPoint,
)

_NO_DB = cast(Session, None)


def _merge_config(params: Mapping[str, Any] | None) -> DivergenceConfig:
    defaults = asdict(DivergenceConfig())
    if params:
        for key, value in params.items():
            if key in defaults:
                defaults[key] = value
    return DivergenceConfig(**defaults)


@register_detector
class DivergenceDetectorPlugin:
    """Walk-forward adapter over ``DivergenceDetectorService`` (FV-covered logic untouched)."""

    id: str = "divergence"
    name: str = "Bullish RSI divergence"
    version: str = "1.0.0"
    description: str = (
        "Detects bullish regular and hidden RSI(14) divergences stamped at the confirming bar "
        "(invalidation at p1.low per #72)."
    )
    directions: tuple[Direction, ...] = ("bullish",)
    sub_types: tuple[str, ...] = ("regular", "hidden")
    overlay_kind: str = "lines"
    default_params: Mapping[str, Any] = asdict(DivergenceConfig())
    required_inputs: frozenset[str] = frozenset({"ohlcv", "rsi_14"})
    min_bars: int = DivergenceConfig().pivot_left_window + 1
    lookback_bars: int = SCREENER_RECENT_BARS
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule=None,
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("sub_type", "grade")
    maturity: Maturity = "stable"
    strategy_maturities: Mapping[str, Maturity] = {
        "BULLISH_CONFIRMED": "stable",
        "BULLISH_AGGRESSIVE": "experimental",
        "BULLISH_EMERGING": "experimental",
    }

    def params_hash(self, params: Mapping[str, Any] | None = None) -> str:
        return canonical_params_hash(asdict(_merge_config(params)))

    def scan(
        self,
        bars: Sequence[MarketBar],
        params: Mapping[str, Any] | None = None,
        *,
        start_idx: int = 0,
    ) -> list[DetectedSignal]:
        cfg = _merge_config(params)
        p_hash = canonical_params_hash(asdict(cfg))

        # Keep only bars with valid RSI(14) and track mapping back to original bar index.
        points: list[PriceRsiPoint] = []
        point_to_bar_idx: list[int] = []
        for idx, bar in enumerate(bars):
            rsi = bar.rsi_14
            if rsi is None:
                continue
            points.append(
                PriceRsiPoint(
                    date=bar.date,
                    low=bar.low,
                    close=bar.close,
                    rsi=rsi,
                )
            )
            point_to_bar_idx.append(idx)

        if len(points) <= cfg.pivot_left_window:
            return []

        detector = DivergenceDetectorService(_NO_DB, cfg)
        seen: set[str] = set()
        signals: list[DetectedSignal] = []

        for end_p_idx in range(cfg.pivot_left_window, len(points)):
            bar_idx = point_to_bar_idx[end_p_idx]
            if bar_idx < start_idx:
                continue

            win_start = max(0, end_p_idx - SCREENER_RECENT_BARS + 1)
            window = points[win_start : end_p_idx + 1]
            target_ts = date_to_unix_seconds(points[end_p_idx].date)

            events = detector.detect_for_ticker(ticker_id=0, points=window)
            for event in events:
                sig_ts = as_int(event["signal_timestamp"])
                if sig_ts != target_ts:
                    continue

                strategy_type = str(event["strategy_type"])
                p1_obj = cast(dict[str, Any], event["p1"])
                p2_obj = cast(dict[str, Any], event["p2"])
                dedup_key = (
                    f"{as_int(p1_obj['timestamp'])}:{as_int(p2_obj['timestamp'])}:{strategy_type}"
                )
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)

                inv_raw = event.get("invalidation_level")
                invalidation_level = as_float(inv_raw) if inv_raw is not None else None
                direction: Direction = (
                    "bearish" if strategy_type.upper().startswith("BEARISH") else "bullish"
                )
                sub_type = str(event.get("type", "regular"))
                grade = str(event.get("grade", "neutral"))

                signals.append(
                    DetectedSignal(
                        detector_id=self.id,
                        detector_version=self.version,
                        params_hash=p_hash,
                        dedup_key=dedup_key,
                        sub_type=sub_type,
                        direction=direction,
                        signal_index=bar_idx,
                        signal_date=bars[bar_idx].date,
                        signal_timestamp=sig_ts,
                        entry_price=bars[bar_idx].close,
                        invalidation_level=invalidation_level,
                        target_level=None,
                        geometry={
                            "p1": dict(p1_obj),
                            "p2": dict(p2_obj),
                            "line_style": str(event.get("line_style", "dashed")),
                            "color_hex": str(event.get("color_hex", "#22C55E")),
                        },
                        context={
                            "strategy_type": strategy_type,
                            "grade": grade,
                            "confirmation_degree": as_int(event.get("confirmation_degree", 0)),
                            "trough_timestamp": as_int(event.get("trough_timestamp", sig_ts)),
                            "confirmation_timestamp": as_int(
                                event.get("confirmation_timestamp", sig_ts)
                            ),
                        },
                        bucket={
                            "sub_type": sub_type,
                            "grade": grade,
                        },
                    )
                )

        return signals
