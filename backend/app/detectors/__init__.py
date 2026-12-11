"""Pluggable historical signal detector interface, registry, and built-in adapters (#131)."""

from app.detectors import (  # noqa: F401  (registers plugin, #150)
    bearish_divergence as _bearish_divergence,
)
from app.detectors import divergence as _divergence  # noqa: F401  (registers plugin)
from app.detectors import (  # noqa: F401  (registers non-default v1.1.0, #187)
    divergence_v11 as _divergence_v11,
)
from app.detectors import (  # noqa: F401  (registers plugin, #150)
    mean_reversion as _mean_reversion,
)
from app.detectors import (  # noqa: F401  (registers plugin, #150)
    mtf_confluence as _mtf_confluence,
)
from app.detectors import (  # noqa: F401  (registers plugin, #150)
    pocket_pivot as _pocket_pivot,
)
from app.detectors import rs_breakout as _rs_breakout  # noqa: F401  (registers plugin, #150)
from app.detectors import triangle as _triangle  # noqa: F401  (registers plugin)
from app.detectors import (  # noqa: F401  (registers plugin, #150)
    volatility_squeeze as _volatility_squeeze,
)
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
    detector_versions,
    get_detector,
    list_detectors,
    register_detector,
    resolve_detector_spec,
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
    "detector_versions",
    "get_detector",
    "list_detectors",
    "register_detector",
    "resolve_detector_spec",
    "stream_ticker_bars",
]
