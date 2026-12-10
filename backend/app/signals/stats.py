"""Bucket statistics aggregator with cluster-bootstrap CIs and random baseline (#132)."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.evaluation.evaluator import _cluster_bootstrap
from app.models.index import Index
from app.models.price import DailyPrice
from app.models.signal import SignalBucketStats, SignalEvent, SignalOutcome
from app.models.ticker import Ticker
from app.signals.grader import ALL_BUCKET_HASH, compute_bucket_hash

LOW_SAMPLE_THRESHOLD: int = 30
DEFAULT_BOOTSTRAP_SAMPLES: int = 1000
DEFAULT_BOOTSTRAP_SEED: int = 42
SCOPE_ALL: str = "ALL"
STRATEGY_HASH_PREFIX: str = "strat:"


def compute_strategy_bucket_hash(strategy_id: str) -> str:
    """Deterministic <=32-char hash for per-strategy rollups in ``signal_bucket_stats``."""
    digest = hashlib.sha256(strategy_id.encode("utf-8")).hexdigest()[:16]
    return f"{STRATEGY_HASH_PREFIX}{digest}"


def extract_strategy_id(
    detector_id: str,
    direction: str,
    sub_type: str,
    context: Mapping[str, Any] | None = None,
) -> str:
    """Derive the canonical strategy identifier for a persisted ``SignalEvent``."""
    if context:
        raw_strategy = context.get("strategy_type")
        if isinstance(raw_strategy, str) and raw_strategy.strip():
            return raw_strategy.strip()
    if detector_id == "triangle":
        return "BREAKOUT_BULLISH" if direction == "bullish" else "BREAKOUT_BEARISH"
    return str(sub_type)


@dataclass(frozen=True)
class _OutcomeRow:
    ticker_id: int
    symbol: str
    index_code: str | None
    detector_id: str
    detector_version: str
    signal_date: date
    direction: str
    sub_type: str
    context: dict[str, Any]
    bucket: dict[str, Any]
    horizon_bars: int
    status: str
    exit_return_pct: float | None
    fee_bps: float
    mfe_pct: float | None
    mae_pct: float | None


def _compute_ticker_baseline_means(
    db: Session,
    ticker_ids: Sequence[int],
    horizons: Sequence[int],
) -> dict[tuple[int, int], float]:
    """Compute per-(ticker_id, horizon) mean raw bullish H-bar return in percent.

    Streams one ticker's close series at a time so memory stays O(max_bars_per_ticker).
    Bearish signals negate the bullish mean return before subtracting fee_pct.
    """
    if not ticker_ids or not horizons:
        return {}

    unique_horizons = sorted(set(horizons))
    means: dict[tuple[int, int], float] = {}

    for tid in sorted(set(ticker_ids)):
        closes = [
            float(c)
            for (c,) in db.execute(
                select(DailyPrice.close)
                .where(DailyPrice.ticker_id == tid, DailyPrice.close.is_not(None))
                .order_by(DailyPrice.date.asc())
            ).all()
            if c is not None and float(c) > 0.0
        ]
        n_bars = len(closes)
        if n_bars < 2:
            continue
        arr = np.asarray(closes, dtype=np.float64)
        for h in unique_horizons:
            if n_bars <= h:
                continue
            rets = ((arr[h:] - arr[:-h]) / arr[:-h]) * 100.0
            means[(tid, h)] = float(np.mean(rets))

    return means


def _aggregate_group(
    rows: Sequence[_OutcomeRow],
    baseline_means: Mapping[tuple[int, int], float],
    *,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    """Compute AuditStats fields for one (detector, version, bucket, horizon, scope) group."""
    hits = 0
    misses = 0
    invalidated = 0
    pending = 0

    exit_rets: list[float] = []
    hit_flags: list[float] = []
    mfe_vals: list[float] = []
    mae_vals: list[float] = []
    base_rets: list[float] = []
    cluster_keys: list[tuple[str, int, int]] = []

    for row in rows:
        if row.status == "pending":
            pending += 1
            continue

        if row.status == "hit":
            hits += 1
            hit_flags.append(1.0)
        elif row.status == "miss":
            misses += 1
            hit_flags.append(0.0)
        elif row.status == "invalidated":
            invalidated += 1
            hit_flags.append(0.0)
        else:
            continue

        exit_val = float(row.exit_return_pct) if row.exit_return_pct is not None else 0.0
        exit_rets.append(exit_val)

        if row.mfe_pct is not None:
            mfe_vals.append(float(row.mfe_pct))
        if row.mae_pct is not None:
            mae_vals.append(float(row.mae_pct))

        iso_year, iso_week, _ = row.signal_date.isocalendar()
        cluster_keys.append((row.symbol, iso_year, iso_week))

        base_raw = baseline_means.get((row.ticker_id, row.horizon_bars))
        if base_raw is not None:
            signed_base = base_raw if row.direction == "bullish" else -base_raw
            base_rets.append(signed_base - (row.fee_bps / 100.0))

    n = hits + misses + invalidated
    if n == 0:
        return {
            "n": 0,
            "hits": 0,
            "misses": 0,
            "invalidated": 0,
            "pending": pending,
            "win_rate": None,
            "expectancy_pct": None,
            "ci_low": None,
            "ci_high": None,
            "win_rate_ci_low": None,
            "win_rate_ci_high": None,
            "avg_mfe_pct": None,
            "avg_mae_pct": None,
            "invalidation_rate": None,
            "baseline_excess_pct": None,
            "baseline_excess_ci_low": None,
            "baseline_excess_ci_high": None,
            "low_sample": True,
        }

    ret_arr = np.asarray(exit_rets, dtype=np.float64)
    hit_arr = np.asarray(hit_flags, dtype=np.float64)
    win_rate = hits / n
    expectancy_pct = float(np.mean(ret_arr))
    invalidation_rate = invalidated / n
    avg_mfe_pct = float(np.mean(mfe_vals)) if mfe_vals else None
    avg_mae_pct = float(np.mean(mae_vals)) if mae_vals else None

    # The baseline is per-(ticker, horizon), so it is paired row by row with each
    # signal. The excess CI resamples (signal - baseline) over the same
    # (symbol, ISO week) clusters as the expectancy CI (#186 edge gate).
    baseline_excess_pct: float | None = None
    base_arr: np.ndarray | None = None
    if len(base_rets) == n:
        base_arr = np.asarray(base_rets, dtype=np.float64)
        baseline_excess_pct = expectancy_pct - float(np.mean(base_arr))

    _, ret_ci, hit_ci, exc_ci, _ = _cluster_bootstrap(
        cluster_keys=cluster_keys,
        sig_rets=ret_arr,
        sig_hits=hit_arr,
        base_rets=base_arr,
        base_hits=np.zeros_like(hit_arr) if base_arr is not None else None,
        n_bootstrap=n_bootstrap,
        rng=rng,
    )

    return {
        "n": n,
        "hits": hits,
        "misses": misses,
        "invalidated": invalidated,
        "pending": pending,
        "win_rate": win_rate,
        "expectancy_pct": expectancy_pct,
        "ci_low": ret_ci[0],
        "ci_high": ret_ci[1],
        "win_rate_ci_low": hit_ci[0],
        "win_rate_ci_high": hit_ci[1],
        "avg_mfe_pct": avg_mfe_pct,
        "avg_mae_pct": avg_mae_pct,
        "invalidation_rate": invalidation_rate,
        "baseline_excess_pct": baseline_excess_pct,
        "baseline_excess_ci_low": exc_ci[0] if exc_ci is not None else None,
        "baseline_excess_ci_high": exc_ci[1] if exc_ci is not None else None,
        "low_sample": n < LOW_SAMPLE_THRESHOLD,
    }


def rebuild_bucket_stats(
    db: Session,
    *,
    detector_ids: Sequence[str] | None = None,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    n_bootstrap: int = DEFAULT_BOOTSTRAP_SAMPLES,
) -> int:
    """Rebuild ``signal_bucket_stats`` from persisted ``signal_events`` + ``signal_outcomes``.

    Computes both per-bucket rows and an overall ``bucket_hash='all'`` rollup per
    ``(detector_id, detector_version, horizon_bars, scope)``, for ``scope='ALL'`` and
    for each ``index_code`` present.
    """
    stmt = (
        select(
            SignalEvent.ticker_id,
            Ticker.symbol,
            Index.code.label("index_code"),
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.signal_date,
            SignalEvent.direction,
            SignalEvent.sub_type,
            SignalEvent.context,
            SignalEvent.bucket,
            SignalOutcome.horizon_bars,
            SignalOutcome.status,
            SignalOutcome.exit_return_pct,
            SignalOutcome.fee_bps,
            SignalOutcome.mfe_pct,
            SignalOutcome.mae_pct,
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .outerjoin(Index, Index.id == Ticker.index_id)
    )
    if detector_ids:
        stmt = stmt.where(SignalEvent.detector_id.in_(list(detector_ids)))

    raw_rows = db.execute(stmt).all()

    # Clear existing stats for the rebuilt detector(s).
    del_stmt = delete(SignalBucketStats)
    if detector_ids:
        del_stmt = del_stmt.where(SignalBucketStats.detector_id.in_(list(detector_ids)))
    db.execute(del_stmt)

    if not raw_rows:
        db.commit()
        return 0

    outcome_rows: list[_OutcomeRow] = []
    ticker_ids: set[int] = set()
    horizons: set[int] = set()
    for r in raw_rows:
        ticker_ids.add(int(r.ticker_id))
        horizons.add(int(r.horizon_bars))
        outcome_rows.append(
            _OutcomeRow(
                ticker_id=int(r.ticker_id),
                symbol=str(r.symbol),
                index_code=str(r.index_code).upper() if r.index_code else None,
                detector_id=str(r.detector_id),
                detector_version=str(r.detector_version),
                signal_date=r.signal_date,
                direction=str(r.direction),
                sub_type=str(r.sub_type),
                context=dict(r.context) if r.context else {},
                bucket=dict(r.bucket) if r.bucket else {},
                horizon_bars=int(r.horizon_bars),
                status=str(r.status),
                exit_return_pct=float(r.exit_return_pct) if r.exit_return_pct is not None else None,
                fee_bps=float(r.fee_bps),
                mfe_pct=float(r.mfe_pct) if r.mfe_pct is not None else None,
                mae_pct=float(r.mae_pct) if r.mae_pct is not None else None,
            )
        )

    baseline_means = _compute_ticker_baseline_means(db, sorted(ticker_ids), sorted(horizons))

    # Group by (detector_id, detector_version, bucket_hash, horizon_bars, scope)
    groups: dict[tuple[str, str, str, int, str], list[_OutcomeRow]] = defaultdict(list)
    bucket_payloads: dict[tuple[str, str, str], dict[str, Any]] = {}

    for row in outcome_rows:
        b_hash = compute_bucket_hash({k: str(v) for k, v in row.bucket.items()})
        strategy_id = extract_strategy_id(row.detector_id, row.direction, row.sub_type, row.context)
        s_hash = compute_strategy_bucket_hash(strategy_id)
        scopes = [SCOPE_ALL]
        if row.index_code:
            scopes.append(row.index_code)

        for scope in scopes:
            # Specific bucket
            if b_hash != ALL_BUCKET_HASH:
                groups[
                    (row.detector_id, row.detector_version, b_hash, row.horizon_bars, scope)
                ].append(row)
                bucket_payloads[(row.detector_id, row.detector_version, b_hash)] = dict(row.bucket)
            # Strategy-level rollup (for GET /detectors track_record per strategy)
            groups[(row.detector_id, row.detector_version, s_hash, row.horizon_bars, scope)].append(
                row
            )
            bucket_payloads[(row.detector_id, row.detector_version, s_hash)] = {
                "strategy": strategy_id
            }
            # Overall detector rollup (bucket_hash='all')
            groups[
                (row.detector_id, row.detector_version, ALL_BUCKET_HASH, row.horizon_bars, scope)
            ].append(row)
            bucket_payloads[(row.detector_id, row.detector_version, ALL_BUCKET_HASH)] = {}

    rng = np.random.default_rng(seed)
    now = datetime.now(timezone.utc)
    inserted = 0

    for key in sorted(groups.keys()):
        det_id, det_ver, b_hash, horizon, scope = key
        agg = _aggregate_group(
            groups[key],
            baseline_means,
            n_bootstrap=n_bootstrap,
            rng=rng,
        )
        db.add(
            SignalBucketStats(
                detector_id=det_id,
                detector_version=det_ver,
                bucket_hash=b_hash,
                horizon_bars=horizon,
                scope=scope,
                bucket=bucket_payloads.get((det_id, det_ver, b_hash), {}),
                computed_at=now,
                **agg,
            )
        )
        inserted += 1

    db.commit()
    return inserted
