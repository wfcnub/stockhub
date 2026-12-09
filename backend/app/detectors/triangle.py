"""Thin SignalDetector adapter for triangle breakouts (#131)."""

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
from app.services.triangle_detector import (
    BREAKOUT_DIRECTION_BEARISH,
    BREAKOUT_DIRECTION_BULLISH,
    TRIANGLE_STATE_BREAKOUT,
    PriceBar,
    TriangleConfig,
    TriangleDetectorService,
)

_NO_DB = cast(Session, None)


def _merge_config(params: Mapping[str, Any] | None) -> TriangleConfig:
    defaults = asdict(TriangleConfig())
    if params:
        for key, value in params.items():
            if key in defaults:
                defaults[key] = value
    return TriangleConfig(**defaults)


def classify_confidence_tier(confidence_score: int) -> str:
    """Bucket confidence score per Mirabel's sign-off: >=75 high, 50-74 mid, <50 low."""
    if confidence_score >= 75:
        return "high"
    if confidence_score >= 50:
        return "mid"
    return "low"


def classify_volume_tier(volume_ratio: float | None) -> str:
    """Bucket volume ratio per Mirabel's sign-off: >=1.2x high, 0.7-1.2x normal, <0.7x low."""
    if volume_ratio is None:
        return "unknown"
    if volume_ratio >= 1.2:
        return "high"
    if volume_ratio >= 0.7:
        return "normal"
    return "low"


def _compute_measured_move_target(
    entry_price: float,
    direction: Direction,
    upper_line: Mapping[str, Any],
    lower_line: Mapping[str, Any],
) -> float | None:
    upper_start = upper_line.get("start_price")
    lower_start = lower_line.get("start_price")
    if upper_start is None or lower_start is None:
        return None
    height = as_float(upper_start) - as_float(lower_start)
    if height <= 0.0:
        return None
    if direction == "bullish":
        return entry_price + height
    target = entry_price - height
    return target if target > 0.0 else None


@register_detector
class TriangleDetectorPlugin:
    """Walk-forward adapter over ``TriangleDetectorService`` (breakout events only)."""

    id: str = "triangle"
    name: str = "Triangle breakout"
    version: str = "1.0.0"
    description: str = (
        "Detects symmetrical, ascending, and descending triangle breakouts with measured-move "
        "targets and confidence/volume bucketing."
    )
    directions: tuple[Direction, ...] = ("bullish", "bearish")
    sub_types: tuple[str, ...] = ("symmetrical", "ascending", "descending")
    overlay_kind: str = "lines"
    default_params: Mapping[str, Any] = asdict(TriangleConfig())
    required_inputs: frozenset[str] = frozenset({"ohlcv"})
    min_bars: int = TriangleConfig().lookback_bars
    lookback_bars: int = TriangleConfig().lookback_bars
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule="measured_move",
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("direction", "confidence_tier", "volume_tier")
    maturity: Maturity = "stable"
    strategy_maturities: Mapping[str, Maturity] = {
        "BREAKOUT_BULLISH": "stable",
        "BREAKOUT_BEARISH": "stable",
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
        if len(bars) < cfg.lookback_bars:
            return []

        p_hash = canonical_params_hash(asdict(cfg))
        detector = TriangleDetectorService(_NO_DB, cfg)
        price_bars = [
            PriceBar(
                date=b.date,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
            for b in bars
        ]

        seen: set[str] = set()
        signals: list[DetectedSignal] = []
        first_idx = max(cfg.lookback_bars - 1, start_idx)

        for end_idx in range(first_idx, len(price_bars)):
            window = price_bars[end_idx - cfg.lookback_bars + 1 : end_idx + 1]
            target_ts = date_to_unix_seconds(price_bars[end_idx].date)

            events = detector.detect_for_ticker(ticker_id=0, bars=window)
            for event in events:
                if str(event.get("state")) != TRIANGLE_STATE_BREAKOUT:
                    continue
                sig_ts = as_int(event["signal_timestamp"])
                if sig_ts != target_ts:
                    continue

                direction_raw = event.get("breakout_direction")
                if direction_raw not in (BREAKOUT_DIRECTION_BULLISH, BREAKOUT_DIRECTION_BEARISH):
                    continue
                direction: Direction = "bullish" if direction_raw == "bullish" else "bearish"
                triangle_type = str(event.get("triangle_type", "symmetrical"))
                formation_start_ts = as_int(event["formation_start_timestamp"])
                dedup_key = f"{formation_start_ts}:{triangle_type}:{direction}"
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)

                inv_raw = event.get("invalidation_level")
                invalidation_level = as_float(inv_raw) if inv_raw is not None else None
                upper_line = cast(dict[str, Any], event.get("upper_line", {}))
                lower_line = cast(dict[str, Any], event.get("lower_line", {}))
                entry_price = bars[end_idx].close
                target_level = _compute_measured_move_target(
                    entry_price, direction, upper_line, lower_line
                )

                confidence_score = as_int(event.get("confidence_score", 0))
                vol_raw = event.get("volume_ratio")
                volume_ratio = as_float(vol_raw) if vol_raw is not None else None

                signals.append(
                    DetectedSignal(
                        detector_id=self.id,
                        detector_version=self.version,
                        params_hash=p_hash,
                        dedup_key=dedup_key,
                        sub_type=triangle_type,
                        direction=direction,
                        signal_index=end_idx,
                        signal_date=bars[end_idx].date,
                        signal_timestamp=sig_ts,
                        entry_price=entry_price,
                        invalidation_level=invalidation_level,
                        target_level=target_level,
                        geometry={
                            "upper_line": dict(upper_line),
                            "lower_line": dict(lower_line),
                            "formation_start_timestamp": formation_start_ts,
                            "apex_timestamp": as_int(event.get("apex_timestamp", sig_ts)),
                            "line_style": str(event.get("line_style", "solid")),
                            "color_hex": str(event.get("color_hex", "#22C55E")),
                        },
                        context={
                            "confidence_score": confidence_score,
                            "confidence_level": str(event.get("confidence_level", "low")),
                            "volume_ratio": volume_ratio,
                            "upper_touch_count": as_int(event.get("upper_touch_count", 0)),
                            "lower_touch_count": as_int(event.get("lower_touch_count", 0)),
                            "total_touch_count": as_int(event.get("total_touch_count", 0)),
                            "breakout_close_count": as_int(event.get("breakout_close_count", 0)),
                        },
                        bucket={
                            "direction": direction,
                            "confidence_tier": classify_confidence_tier(confidence_score),
                            "volume_tier": classify_volume_tier(volume_ratio),
                        },
                    )
                )

        return signals
