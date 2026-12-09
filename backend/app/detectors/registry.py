"""Detector plugin registry and metadata serializer (#131)."""

from __future__ import annotations

import builtins
import re
from typing import Any

from app.detectors.base import MAX_BUCKET_KEYS, SignalDetector

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _validate_detector(detector: SignalDetector) -> None:
    if not isinstance(detector, SignalDetector):
        raise TypeError(f"{detector!r} does not satisfy SignalDetector protocol")
    if not _ID_RE.match(detector.id):
        raise ValueError(f"Invalid detector id {detector.id!r}; expected lowercase snake_case")
    if not _SEMVER_RE.match(detector.version):
        raise ValueError(f"Detector {detector.id!r} version {detector.version!r} must be semver")
    if not detector.directions:
        raise ValueError(f"Detector {detector.id!r} must declare at least one direction")
    if detector.min_bars < 1:
        raise ValueError(f"Detector {detector.id!r} min_bars must be >= 1")
    if detector.lookback_bars < detector.min_bars:
        raise ValueError(f"Detector {detector.id!r} lookback_bars must be >= min_bars")
    if len(detector.bucket_keys) > MAX_BUCKET_KEYS:
        raise ValueError(
            f"Detector {detector.id!r} declares {len(detector.bucket_keys)} bucket_keys; "
            f"max is {MAX_BUCKET_KEYS}"
        )
    if detector.grading_config.default_horizon not in detector.grading_config.horizons:
        raise ValueError(
            f"Detector {detector.id!r} default_horizon "
            f"{detector.grading_config.default_horizon} not in horizons "
            f"{detector.grading_config.horizons}"
        )


class DetectorRegistry:
    """In-memory registry of signal detector plugins."""

    def __init__(self) -> None:
        self._detectors: dict[str, SignalDetector] = {}

    def register(self, detector: SignalDetector, *, replace: bool = False) -> SignalDetector:
        """Validate and register a detector instance."""
        _validate_detector(detector)
        if detector.id in self._detectors and not replace:
            raise ValueError(f"Detector {detector.id!r} is already registered")
        self._detectors[detector.id] = detector
        return detector

    def get(self, detector_id: str) -> SignalDetector:
        """Look up a registered detector by id or raise ``KeyError``."""
        if detector_id not in self._detectors:
            raise KeyError(f"Unknown detector: {detector_id!r}")
        return self._detectors[detector_id]

    def list(self) -> builtins.list[SignalDetector]:
        """Return all registered detectors in deterministic id order."""
        return [self._detectors[k] for k in sorted(self._detectors)]

    def ids(self) -> builtins.list[str]:
        """Return all registered detector ids in sorted order."""
        return sorted(self._detectors)

    def __contains__(self, detector_id: str) -> bool:
        return detector_id in self._detectors


_DEFAULT_REGISTRY = DetectorRegistry()


def register_detector(
    target: Any = None,
    *,
    registry: DetectorRegistry | None = None,
    replace: bool = False,
) -> Any:
    """Decorator/helper that registers a ``SignalDetector`` class or instance."""
    reg = registry if registry is not None else _DEFAULT_REGISTRY

    def _apply(obj: Any) -> Any:
        instance = obj() if isinstance(obj, type) else obj
        reg.register(instance, replace=replace)
        return obj

    if target is not None:
        return _apply(target)
    return _apply


def get_detector(detector_id: str) -> SignalDetector:
    """Return a detector from the default registry."""
    return _DEFAULT_REGISTRY.get(detector_id)


def list_detectors() -> list[SignalDetector]:
    """Return all detectors from the default registry."""
    return _DEFAULT_REGISTRY.list()


def detector_metadata(detector: SignalDetector) -> dict[str, Any]:
    """Serialize a detector's public metadata for ``GET /api/v1/detectors``."""
    return {
        "id": detector.id,
        "name": detector.name,
        "version": detector.version,
        "description": detector.description,
        "maturity": getattr(detector, "maturity", "stable"),
        "directions": list(detector.directions),
        "sub_types": list(detector.sub_types),
        "horizons": list(detector.grading_config.horizons),
        "default_horizon": detector.grading_config.default_horizon,
        "bucket_keys": list(detector.bucket_keys),
        "overlay_kind": detector.overlay_kind,
        "default_params": dict(detector.default_params),
    }
