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
    """In-memory registry of signal detector plugins, keyed by ``(id, version)`` (#187).

    Each id has one *default* version: the one the API, the screeners and the
    post-sync update use. The first version registered for an id is its default
    unless a later registration passes ``default=True``. Other versions (e.g. a
    candidate under out-of-sample review) are reachable only by explicit version,
    so registering them never changes production behaviour.
    """

    def __init__(self) -> None:
        self._versions: dict[str, dict[str, SignalDetector]] = {}
        self._default: dict[str, str] = {}

    def register(
        self,
        detector: SignalDetector,
        *,
        replace: bool = False,
        default: bool | None = None,
    ) -> SignalDetector:
        """Validate and register a detector instance."""
        _validate_detector(detector)
        has_default = detector.id in self._default
        if default is False and not has_default:
            raise ValueError(f"Detector {detector.id!r} has no default version; register one first")
        versions = self._versions.setdefault(detector.id, {})
        if detector.version in versions and not replace:
            raise ValueError(
                f"Detector {detector.id!r} version {detector.version!r} is already registered"
            )
        versions[detector.version] = detector
        if default or not has_default:
            self._default[detector.id] = detector.version
        return detector

    def get(self, detector_id: str, version: str | None = None) -> SignalDetector:
        """Look up a detector's default (or a specific) version, or raise ``KeyError``."""
        if detector_id not in self._versions:
            raise KeyError(f"Unknown detector: {detector_id!r}")
        ver = version if version is not None else self._default[detector_id]
        try:
            return self._versions[detector_id][ver]
        except KeyError as exc:
            raise KeyError(f"Unknown detector version: {detector_id!r}@{ver}") from exc

    def versions(self, detector_id: str) -> builtins.list[str]:
        """All registered versions of ``detector_id`` in registration order."""
        if detector_id not in self._versions:
            raise KeyError(f"Unknown detector: {detector_id!r}")
        return builtins.list(self._versions[detector_id])

    def list(self) -> builtins.list[SignalDetector]:
        """Return the default version of every detector, in deterministic id order."""
        return [self.get(k) for k in sorted(self._versions)]

    def ids(self) -> builtins.list[str]:
        """Return all registered detector ids in sorted order."""
        return sorted(self._versions)

    def __contains__(self, detector_id: str) -> bool:
        return detector_id in self._versions


_DEFAULT_REGISTRY = DetectorRegistry()


def register_detector(
    target: Any = None,
    *,
    registry: DetectorRegistry | None = None,
    replace: bool = False,
    default: bool | None = None,
) -> Any:
    """Decorator/helper that registers a ``SignalDetector`` class or instance."""
    reg = registry if registry is not None else _DEFAULT_REGISTRY

    def _apply(obj: Any) -> Any:
        instance = obj() if isinstance(obj, type) else obj
        reg.register(instance, replace=replace, default=default)
        return obj

    if target is not None:
        return _apply(target)
    return _apply


def get_detector(detector_id: str, version: str | None = None) -> SignalDetector:
    """Return a detector's default (or a specific) version from the default registry."""
    return _DEFAULT_REGISTRY.get(detector_id, version)


def resolve_detector_spec(spec: str) -> SignalDetector:
    """Resolve ``"id"`` (default version) or ``"id@version"`` from the default registry."""
    det_id, _, version = spec.strip().partition("@")
    return _DEFAULT_REGISTRY.get(det_id.strip(), version.strip() or None)


def detector_versions(detector_id: str) -> list[str]:
    """All registered versions of a detector in the default registry."""
    return _DEFAULT_REGISTRY.versions(detector_id)


def list_detectors() -> list[SignalDetector]:
    """Return the default version of every detector from the default registry."""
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
