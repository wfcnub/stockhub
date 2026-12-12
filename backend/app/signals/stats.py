"""Bucket statistics aggregator with cluster-bootstrap CIs and random baseline (#132)."""

from __future__ import annotations

import hashlib
import math
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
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


# Past-only random-entry baseline (#302). For a signal on day D the baseline is the arithmetic
# mean of the ticker's H-bar simple close-to-close returns whose *end* bar is dated before D,
# over the last BASELINE_WINDOW_BARS such returns. It is a mean, like the signal leg
# (expectancy_pct): a median sits below the mean for right-skewed returns and would hand every
# long a free excess and every short a penalty (Mirabel, #302 reopen).
BASELINE_WINDOW_BARS: int = 504  # about two trading years
BASELINE_MIN_RETURNS: int = 60  # fewer past returns -> no baseline for that signal


class PastBaseline:
    """Per-(ticker, horizon) rolling means of past H-bar returns, looked up by signal date.

    Holds one int32 date array per ticker and one float32 mean array per (ticker, horizon),
    so a full IDX universe is a few tens of MB. ``get`` uses no bar dated on or after the
    signal date.
    """

    __slots__ = ("_dates", "_means")

    def __init__(self) -> None:
        self._dates: dict[int, np.ndarray] = {}
        self._means: dict[tuple[int, int], np.ndarray] = {}

    def add_ticker(
        self,
        ticker_id: int,
        dates: Sequence[date],
        closes: Sequence[float],
        horizons: Sequence[int],
    ) -> None:
        """Index one ticker's ascending ``dates`` / positive ``closes`` for ``horizons``."""
        n = len(closes)
        if n < 2:
            return
        self._dates[ticker_id] = np.fromiter((d.toordinal() for d in dates), np.int32, n)
        arr = np.asarray(closes, dtype=np.float64)
        for h in sorted(set(horizons)):
            if n <= h:
                continue
            avg = np.full(n, np.nan, dtype=np.float32)
            rets = pd.Series(((arr[h:] - arr[:-h]) / arr[:-h]) * 100.0)
            # avg[j] = mean of the returns ending at bars j-W+1..j (return ending at j uses
            # closes j-h..j).
            avg[h:] = (
                rets.rolling(BASELINE_WINDOW_BARS, min_periods=BASELINE_MIN_RETURNS)
                .mean()
                .to_numpy(dtype=np.float32)
            )
            self._means[(ticker_id, h)] = avg

    def get(self, ticker_id: int, horizon: int, signal_date: date) -> float | None:
        """Raw bullish baseline in percent for a signal on ``signal_date``, or None."""
        avg = self._means.get((ticker_id, horizon))
        if avg is None:
            return None
        dates = self._dates[ticker_id]
        # Index of the last bar strictly before the signal date.
        last = int(np.searchsorted(dates, signal_date.toordinal(), side="left")) - 1
        if last < 0:
            return None
        value = avg[last]
        return None if np.isnan(value) else float(value)

    def __len__(self) -> int:
        return len(self._means)


def compute_past_baselines(
    db: Session,
    ticker_ids: Sequence[int],
    horizons: Sequence[int],
) -> PastBaseline:
    """Build the past-only baseline (#302) for ``ticker_ids`` x ``horizons``.

    Streams one ticker's close series at a time; only the compact arrays are kept.
    """
    out = PastBaseline()
    if not ticker_ids or not horizons:
        return out
    unique_horizons = sorted(set(horizons))
    for tid in sorted(set(ticker_ids)):
        rows = db.execute(
            select(DailyPrice.date, DailyPrice.close)
            .where(DailyPrice.ticker_id == tid, DailyPrice.close.is_not(None))
            .order_by(DailyPrice.date.asc())
        ).all()
        kept = [(d, float(c)) for d, c in rows if c is not None and float(c) > 0.0]
        if len(kept) < 2:
            continue
        out.add_ticker(tid, [d for d, _ in kept], [c for _, c in kept], unique_horizons)
    return out


def signed_baseline(
    baseline: PastBaseline,
    ticker_id: int,
    horizon: int,
    signal_date: date,
    direction: str,
    fee_bps: float,
) -> float | None:
    """Fee-adjusted baseline in the signal's direction (bearish negates), or None."""
    raw = baseline.get(ticker_id, horizon, signal_date)
    if raw is None:
        return None
    return (raw if direction == "bullish" else -raw) - fee_bps / 100.0


class _GroupAcc:
    """Compact running totals of one stats group (#277).

    Keeps arrays of floats instead of row objects, so a 60k-event detector fits in a few MB.
    ``cluster`` is any hashable (symbol, ISO year, ISO week) stand-in; ints are cheapest.
    """

    __slots__ = (
        "hits", "misses", "invalidated", "pending", "exit_rets", "hit_flags",
        "mfe_sum", "mfe_n", "mae_sum", "mae_n", "base_rets", "clusters",
    )  # fmt: skip

    def __init__(self) -> None:
        self.hits = self.misses = self.invalidated = self.pending = 0
        self.exit_rets = array("d")
        self.hit_flags = array("d")
        self.mfe_sum = self.mae_sum = 0.0
        self.mfe_n = self.mae_n = 0
        self.base_rets = array("d")
        self.clusters: list[Any] = []

    def add(
        self,
        status: str,
        exit_return_pct: float | None,
        mfe_pct: float | None,
        mae_pct: float | None,
        cluster: Any,
        base_ret: float | None,
    ) -> None:
        """``base_ret`` is the signed, fee-adjusted baseline return, or None when unknown."""
        if status == "pending":
            self.pending += 1
            return
        if status == "hit":
            self.hits += 1
            self.hit_flags.append(1.0)
        elif status == "miss":
            self.misses += 1
            self.hit_flags.append(0.0)
        elif status == "invalidated":
            self.invalidated += 1
            self.hit_flags.append(0.0)
        else:
            return
        self.exit_rets.append(float(exit_return_pct) if exit_return_pct is not None else 0.0)
        if mfe_pct is not None:
            self.mfe_sum += float(mfe_pct)
            self.mfe_n += 1
        if mae_pct is not None:
            self.mae_sum += float(mae_pct)
            self.mae_n += 1
        self.clusters.append(cluster)
        self.base_rets.append(base_ret if base_ret is not None else math.nan)

    def add_row(self, row: _OutcomeRow, baseline: PastBaseline) -> None:
        iso_year, iso_week, _ = row.signal_date.isocalendar()
        base_ret = signed_baseline(
            baseline, row.ticker_id, row.horizon_bars, row.signal_date, row.direction, row.fee_bps
        )
        self.add(
            row.status,
            row.exit_return_pct,
            row.mfe_pct,
            row.mae_pct,
            (row.symbol, iso_year, iso_week),
            base_ret,
        )


def _aggregate_group(
    rows: Sequence[_OutcomeRow],
    baseline: PastBaseline,
    *,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    """Compute AuditStats fields for one (detector, version, bucket, horizon, scope) group."""
    acc = _GroupAcc()
    for row in rows:
        acc.add_row(row, baseline)
    return _finalize_group(acc, n_bootstrap=n_bootstrap, rng=rng)


def _finalize_group(
    acc: _GroupAcc, *, n_bootstrap: int, rng: np.random.Generator
) -> dict[str, Any]:
    hits, misses, invalidated, pending = acc.hits, acc.misses, acc.invalidated, acc.pending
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

    ret_arr = np.frombuffer(acc.exit_rets, dtype=np.float64)
    hit_arr = np.frombuffer(acc.hit_flags, dtype=np.float64)
    win_rate = hits / n
    expectancy_pct = float(np.mean(ret_arr))
    invalidation_rate = invalidated / n
    avg_mfe_pct = acc.mfe_sum / acc.mfe_n if acc.mfe_n else None
    avg_mae_pct = acc.mae_sum / acc.mae_n if acc.mae_n else None

    # The baseline is per signal (past-only, #302), so it is paired row by row with each
    # signal. The excess CI resamples (signal - baseline) over the same (symbol, ISO week)
    # clusters as the expectancy CI (#186 edge gate). Signals without enough past bars for a
    # baseline are left out of the excess only.
    base_all = np.frombuffer(acc.base_rets, dtype=np.float64)
    paired = ~np.isnan(base_all)
    has_base = bool(paired.any())
    _, ret_ci, hit_ci, exc_ci, _ = _cluster_bootstrap(
        cluster_keys=acc.clusters,
        sig_rets=ret_arr,
        sig_hits=hit_arr,
        base_rets=base_all if has_base else None,
        base_hits=np.zeros_like(hit_arr) if has_base else None,
        n_bootstrap=n_bootstrap,
        rng=rng,
    )
    baseline_excess_pct: float | None = None
    if has_base:
        baseline_excess_pct = float(np.mean(ret_arr[paired] - base_all[paired]))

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


STREAM_BATCH = 5000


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

    Memory (#277): one detector at a time, rows streamed in batches of ``STREAM_BATCH`` and
    folded straight into compact per-group arrays (``_GroupAcc``), so no event or outcome
    object list is held. Detectors run in sorted order on one RNG, so the result is the same
    as the old all-in-memory build.
    """
    base = (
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

    # Clear existing stats for the rebuilt detector(s).
    del_stmt = delete(SignalBucketStats)
    if detector_ids:
        del_stmt = del_stmt.where(SignalBucketStats.detector_id.in_(list(detector_ids)))
    db.execute(del_stmt)

    det_stmt = select(SignalEvent.detector_id).join(
        SignalOutcome, SignalOutcome.event_id == SignalEvent.id
    )
    if detector_ids:
        det_stmt = det_stmt.where(SignalEvent.detector_id.in_(list(detector_ids)))
    detectors = sorted({str(d) for (d,) in db.execute(det_stmt.distinct()).all()})

    # One past-only baseline for the whole rebuild (#302): every ticker and horizon any rebuilt
    # detector graded. Compact arrays, about 20 MB for ~900 tickers x 1,500 bars x 4 horizons.
    pair_stmt = select(SignalEvent.ticker_id, SignalOutcome.horizon_bars).join(
        SignalOutcome, SignalOutcome.event_id == SignalEvent.id
    )
    if detector_ids:
        pair_stmt = pair_stmt.where(SignalEvent.detector_id.in_(list(detector_ids)))
    pairs = db.execute(pair_stmt.distinct()).all()
    baseline = compute_past_baselines(
        db, sorted({int(t) for t, _ in pairs}), sorted({int(h) for _, h in pairs})
    )

    rng = np.random.default_rng(seed)
    now = datetime.now(timezone.utc)
    inserted = 0
    for det in detectors:
        groups: dict[tuple[str, str, str, int, str], _GroupAcc] = {}
        bucket_payloads: dict[tuple[str, str, str], dict[str, Any]] = {}
        cluster_ids: dict[tuple[str, int, int], int] = {}
        hash_cache: dict[str, str] = {}

        def acc_for(key: tuple[str, str, str, int, str]) -> _GroupAcc:
            acc = groups.get(key)
            if acc is None:
                acc = groups[key] = _GroupAcc()
            return acc

        stream = db.execute(
            base.where(SignalEvent.detector_id == det)
            .order_by(SignalEvent.id, SignalOutcome.horizon_bars)  # reproducible bootstrap CIs
            .execution_options(yield_per=STREAM_BATCH)
        )
        for r in stream:
            det_ver = str(r.detector_version)
            horizon = int(r.horizon_bars)
            bucket = dict(r.bucket) if r.bucket else {}
            bucket_key = repr(sorted(bucket.items()))
            b_hash = hash_cache.get(bucket_key)
            if b_hash is None:
                b_hash = hash_cache[bucket_key] = compute_bucket_hash(
                    {k: str(v) for k, v in bucket.items()}
                )
            direction = str(r.direction)
            strategy_id = extract_strategy_id(
                det, direction, str(r.sub_type), dict(r.context) if r.context else {}
            )
            s_hash = compute_strategy_bucket_hash(strategy_id)
            iso_year, iso_week, _ = r.signal_date.isocalendar()
            cluster = cluster_ids.setdefault((str(r.symbol), iso_year, iso_week), len(cluster_ids))
            base_ret = signed_baseline(
                baseline, int(r.ticker_id), horizon, r.signal_date, direction, float(r.fee_bps)
            )
            scopes = [SCOPE_ALL]
            if r.index_code:
                scopes.append(str(r.index_code).upper())
            for scope in scopes:
                keys = [
                    (det, det_ver, s_hash, horizon, scope),  # strategy-level rollup
                    (det, det_ver, ALL_BUCKET_HASH, horizon, scope),  # detector rollup
                ]
                if b_hash != ALL_BUCKET_HASH:
                    keys.append((det, det_ver, b_hash, horizon, scope))
                for key in keys:
                    acc_for(key).add(
                        str(r.status), r.exit_return_pct, r.mfe_pct, r.mae_pct, cluster, base_ret
                    )
            if b_hash != ALL_BUCKET_HASH:
                bucket_payloads[(det, det_ver, b_hash)] = bucket
            bucket_payloads[(det, det_ver, s_hash)] = {"strategy": strategy_id}
            bucket_payloads[(det, det_ver, ALL_BUCKET_HASH)] = {}

        added: list[SignalBucketStats] = []
        for key in sorted(groups.keys()):
            det_id, det_ver, b_hash, horizon, scope = key
            agg = _finalize_group(groups.pop(key), n_bootstrap=n_bootstrap, rng=rng)
            row = SignalBucketStats(
                detector_id=det_id,
                detector_version=det_ver,
                bucket_hash=b_hash,
                horizon_bars=horizon,
                scope=scope,
                bucket=bucket_payloads.get((det_id, det_ver, b_hash), {}),
                computed_at=now,
                **agg,
            )
            db.add(row)
            added.append(row)
            inserted += 1
        db.flush()
        for row in added:  # keep the session small; the caller's own objects stay attached
            db.expunge(row)

    db.commit()
    return inserted
