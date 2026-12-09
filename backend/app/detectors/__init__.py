"""Pluggable historical signal detector interface, registry, and built-in adapters (#131)."""

from app.detectors import divergence as _divergence  # noqa: F401  (registers plugin)
from app.detectors import triangle as _triangle  # noqa: F401  (registers plugin)
from app.detectors.base import (
    DEFAULT_HORIZON,
    DEFAULT_HORIZONS,
    MAX_BUCKET_KEYS,
    DetectedSignal,
    Direction,
    GradingConfig,
    MarketBar,
    SignalDetector,
    canonical_params_hash,
    date_to_unix_seconds,
)
from app.detectors.divergence import DivergenceDetectorPlugin
from app.detectors.loader import TickerBarsBatch, stream_ticker_bars
from app.detectors.registry import (
    DetectorRegistry,
    detector_metadata,
    get_detector,
    list_detectors,
    register_detector,
)
from app.detectors.triangle import (
    TriangleDetectorPlugin,
    classify_confidence_tier,
    classify_volume_tier,
)

__all__ = [
    "DEFAULT_HORIZON",
    "DEFAULT_HORIZONS",
    "MAX_BUCKET_KEYS",
    "DetectedSignal",
    "DetectorRegistry",
    "Direction",
    "DivergenceDetectorPlugin",
    "GradingConfig",
    "MarketBar",
    "SignalDetector",
    "TickerBarsBatch",
    "TriangleDetectorPlugin",
    "canonical_params_hash",
    "classify_confidence_tier",
    "classify_volume_tier",
    "date_to_unix_seconds",
    "detector_metadata",
    "get_detector",
    "list_detectors",
    "register_detector",
    "stream_ticker_bars",
]
