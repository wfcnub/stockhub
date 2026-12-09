"""Core abstractions for pluggable historical signal detectors (#131)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Literal, Protocol, runtime_checkable

from app.evaluation.evaluator import EvalBar

Direction = Literal["bullish", "bearish"]
Maturity = Literal["stable", "experimental"]
DEFAULT_HORIZONS: tuple[int, ...] = (5, 10, 20, 60)
DEFAULT_HORIZON: int = 20
MAX_BUCKET_KEYS: int = 3


def date_to_unix_seconds(value: date) -> int:
    """Convert a trading date to UTC midnight Unix seconds."""
    return int(datetime(value.year, value.month, value.day, tzinfo=timezone.utc).timestamp())


def canonical_params_hash(params: Mapping[str, Any]) -> str:
    """Deterministic 16-char SHA-256 hex digest of a canonical JSON parameter map."""
    payload = json.dumps(dict(params), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class MarketBar:
    """Single OHLCV + indicator bar passed into causal detector scans."""

    date: date
    open: float | None
    high: float
    low: float
    close: float
    volume: float | None = None
    indicators: Mapping[str, float] = field(default_factory=dict)

    @property
    def rsi_14(self) -> float | None:
        """Convenience accessor for RSI(14) when present."""
        return self.indicators.get("rsi_14")

    @classmethod
    def from_eval_bar(cls, bar: EvalBar) -> MarketBar:
        """Convert an ``app.evaluation.evaluator.EvalBar`` into a ``MarketBar``."""
        indicators: dict[str, float] = {}
        if bar.rsi is not None:
            indicators["rsi_14"] = bar.rsi
        return cls(
            date=bar.date,
            open=None,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
            indicators=indicators,
        )

    def to_eval_bar(self) -> EvalBar:
        """Convert back to ``app.evaluation.evaluator.EvalBar`` for evaluation helpers."""
        return EvalBar(
            date=self.date,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume,
            rsi=self.rsi_14,
        )


@dataclass(frozen=True)
class GradingConfig:
    """Per-detector grading defaults (shared Mirabel rules apply unless overridden)."""

    horizons: tuple[int, ...] = DEFAULT_HORIZONS
    default_horizon: int = DEFAULT_HORIZON
    invalidation_rule: Literal["close_beyond_level", "none"] = "close_beyond_level"
    target_rule: str | None = None
    dedup_cooldown_bars: int = 0


@dataclass(frozen=True)
class DetectedSignal:
    """One causal historical signal emitted by a ``SignalDetector.scan`` call."""

    detector_id: str
    detector_version: str
    params_hash: str
    dedup_key: str
    sub_type: str
    direction: Direction
    signal_index: int
    signal_date: date
    signal_timestamp: int
    entry_price: float
    invalidation_level: float | None
    target_level: float | None = None
    geometry: dict[str, Any] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)
    bucket: dict[str, str] = field(default_factory=dict)


@runtime_checkable
class SignalDetector(Protocol):
    """Protocol every pluggable historical signal detector must implement."""

    id: str
    name: str
    version: str
    description: str
    directions: tuple[Direction, ...]
    sub_types: tuple[str, ...]
    overlay_kind: str
    default_params: Mapping[str, Any]
    required_inputs: frozenset[str]
    min_bars: int
    lookback_bars: int
    grading_config: GradingConfig
    bucket_keys: tuple[str, ...]

    def params_hash(self, params: Mapping[str, Any] | None = None) -> str:
        """Return a stable hash for the effective parameter set."""
        ...

    def scan(
        self,
        bars: Sequence[MarketBar],
        params: Mapping[str, Any] | None = None,
        *,
        start_idx: int = 0,
    ) -> list[DetectedSignal]:
        """Scan ``bars`` causally and return historical signals at or after ``start_idx``.

        Must be pure (no DB calls) and causal: any signal emitted at bar ``i`` may only
        depend on ``bars[:i + 1]``.
        """
        ...
