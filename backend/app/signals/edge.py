"""Edge gate: classify a detector version, strategy or bucket by measured edge (#186).

A signal group has an *edge* only when the 95% cluster-bootstrap CI of its
baseline excess (net signal exit return minus the same ticker's random-entry
return over the same horizon, both net of fee) lies entirely above zero.

- ``edge``: ``baseline_excess_ci_low > 0``
- ``no_edge``: ``baseline_excess_ci_high < 0``
- ``unproven``: the CI straddles zero, the sample is ``low_sample``
  (n < 30), or no stats exist yet.

The default horizon is the detector's ``default_horizon`` (20 bars).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.detectors import SignalDetector, get_detector
from app.models import SignalBucketStats
from app.signals.stats import SCOPE_ALL, compute_strategy_bucket_hash

EdgeStatus = Literal["edge", "no_edge", "unproven"]
EDGE: EdgeStatus = "edge"
NO_EDGE: EdgeStatus = "no_edge"
UNPROVEN: EdgeStatus = "unproven"


def derive_edge_status(
    *,
    low_sample: bool,
    ci_low: float | None,
    ci_high: float | None,
) -> EdgeStatus:
    """Map a baseline-excess CI to an edge status (``low_sample`` wins)."""
    if low_sample or ci_low is None or ci_high is None:
        return UNPROVEN
    if ci_low > 0.0:
        return EDGE
    if ci_high < 0.0:
        return NO_EDGE
    return UNPROVEN


def edge_status_of(stats: Mapping[str, Any]) -> EdgeStatus:
    """Edge status for an AuditStats-shaped mapping."""
    return derive_edge_status(
        low_sample=bool(stats.get("low_sample", True)),
        ci_low=stats.get("baseline_excess_ci_low"),
        ci_high=stats.get("baseline_excess_ci_high"),
    )


def edge_status_of_row(row: SignalBucketStats | None) -> EdgeStatus:
    """Edge status for a persisted ``signal_bucket_stats`` row (``None`` = unproven)."""
    if row is None:
        return UNPROVEN
    return derive_edge_status(
        low_sample=bool(row.low_sample),
        ci_low=row.baseline_excess_ci_low,
        ci_high=row.baseline_excess_ci_high,
    )


def load_strategy_edge_statuses(
    db: Session,
    detector: SignalDetector,
    strategy_ids: Iterable[str],
    *,
    scope: str = SCOPE_ALL,
    horizon: int | None = None,
) -> dict[str, EdgeStatus]:
    """Edge status per strategy for the detector's current version, in one query.

    Strategies without a stats row map to ``unproven``.
    """
    wanted = sorted(set(strategy_ids))
    if not wanted:
        return {}
    h = horizon if horizon is not None else detector.grading_config.default_horizon
    hash_to_strategy = {compute_strategy_bucket_hash(s): s for s in wanted}
    rows = (
        db.execute(
            select(SignalBucketStats).where(
                SignalBucketStats.detector_id == detector.id,
                SignalBucketStats.detector_version == detector.version,
                SignalBucketStats.horizon_bars == h,
                SignalBucketStats.scope == scope,
                SignalBucketStats.bucket_hash.in_(list(hash_to_strategy)),
            )
        )
        .scalars()
        .all()
    )
    result: dict[str, EdgeStatus] = dict.fromkeys(wanted, UNPROVEN)
    for row in rows:
        result[hash_to_strategy[row.bucket_hash]] = edge_status_of_row(row)
    return result


def annotate_screener_rows(
    db: Session,
    detector_id: str,
    rows: list[dict[str, Any]],
    strategy_of: Callable[[dict[str, Any]], str | None],
) -> list[dict[str, Any]]:
    """Set ``edge_status`` on each screener row from its strategy's 20-bar stats.

    ``strategy_of(row)`` returns the row's strategy id, or ``None`` when the row is
    not a gradable signal (e.g. a triangle still in ``potential`` state), which maps
    to ``unproven``. Rows are annotated in place; the backend never filters.
    """
    if not rows:
        return rows
    try:
        detector = get_detector(detector_id)
    except KeyError:
        for row in rows:
            row["edge_status"] = UNPROVEN
        return rows
    strategies = {s for s in (strategy_of(r) for r in rows) if s}
    statuses = load_strategy_edge_statuses(db, detector, strategies)
    for row in rows:
        sid = strategy_of(row)
        row["edge_status"] = statuses.get(sid, UNPROVEN) if sid else UNPROVEN
    return rows
