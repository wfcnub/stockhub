"""Per-market, per-direction calendar-block signal ratings (#351, #352, #353).

Frozen specification signed off by Mirabel on #351 and #352:

- Separate from ``signal_bucket_stats`` so the #342 shadow logger keeps reading the
  frozen legacy pooled ratings.
- Natural key: ``(detector_id, detector_version, strategy_id, direction, bucket_key,
  horizon_bars, rating_market)``. Direction is never pooled and never falls back.
- Market scope: US stocks = ``US_EQ`` (each listing counted once), US ETFs = ``US_ETF``,
  every other exchange on its own (``IDX``, ``SGX``, ``HKEX``, ``TSE``, ``KLSE``, ...).
- Calendar-block t-interval with Bartlett lag-1 neighbour term (same formula for excess
  return and absolute net return):
    - Per non-empty block ``b``: ``S_b`` = sum of returns, ``N_b`` = count,
      ``m = sum(S) / sum(N)``, ``e_b = S_b - m * N_b``, ``B`` = non-empty blocks.
    - ``v0 = sum(e_b^2)``, ``v1 = sum(e_b * e_{b+1})`` over calendar-adjacent blocks
      (a calendar gap contributes no neighbour term).
    - ``V = max(v0 + v1, v0)`` (never narrower than plain block variance).
    - ``se = sqrt(B / (B - 1) * V) / sum(N)``, ``CI = m +/- t(0.975, B - 1) * se``.
- Minimums: ``sample_count >= 30`` and ``block_count >= 24`` (months, ``h <= 20``) or
  ``block_count >= 12`` (quarters, ``h = 60``); otherwise ``unproven``.
- ``actionable`` is ``True`` only when ``horizon_bars == 20`` AND ``edge_status == "edge"``
  AND ``profit_status == "profitable"``. 60-bar ratings are information-only.
"""

from __future__ import annotations

import hashlib
import math
from array import array
from collections.abc import Iterable, Mapping
from datetime import date
from functools import lru_cache
from typing import Any, Literal

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.evaluation.evaluator import _cluster_bootstrap
from app.markets import market_label
from app.models.signal import SignalMarketRating
from app.signals.grader import ALL_BUCKET_HASH

EdgeStatus = Literal["edge", "no_edge", "unproven"]
EDGE: EdgeStatus = "edge"
NO_EDGE: EdgeStatus = "no_edge"
UNPROVEN: EdgeStatus = "unproven"

ProfitStatus = Literal["profitable", "losing", "unproven"]
PROFITABLE: ProfitStatus = "profitable"
LOSING: ProfitStatus = "losing"
PROFIT_UNPROVEN: ProfitStatus = "unproven"

BlockUnit = Literal["month", "quarter"]
BLOCK_MONTH: BlockUnit = "month"
BLOCK_QUARTER: BlockUnit = "quarter"

MIN_SAMPLE_COUNT: int = 30
MIN_MONTH_BLOCKS: int = 24
MIN_QUARTER_BLOCKS: int = 12
ACTIONABLE_HORIZON: int = 20
INFO_ONLY_HORIZON: int = 60


# --------------------------------------------------------------------------- Student's t critical


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for regularized incomplete beta I_x(a, b) (Lentz's method)."""
    max_iter = 200
    eps = 3.0e-14
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) for 0 <= x <= 1."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


@lru_cache(maxsize=512)
def t_crit_975(df: int) -> float:
    """Exact 97.5th percentile of Student's t distribution with ``df >= 1`` degrees of freedom.

    Solves ``I_{df / (df + t^2)}(df / 2, 1 / 2) = 0.05`` by bisection on ``x = df / (df + t^2)``.
    """
    if df < 1:
        raise ValueError(f"df must be >= 1, got {df}")
    a = 0.5 * df
    b = 0.5
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _betainc(a, b, mid) < 0.05:
            lo = mid
        else:
            hi = mid
    x = 0.5 * (lo + hi)
    return math.sqrt(df * (1.0 - x) / x)


# --------------------------------------------------------------------------- calendar-block CI


def block_unit_for_horizon(horizon_bars: int) -> BlockUnit:
    """Calendar block unit: months for horizons <= 20 bars, quarters for 60 bars."""
    return BLOCK_MONTH if horizon_bars <= 20 else BLOCK_QUARTER


def min_blocks_for_unit(block_unit: BlockUnit) -> int:
    return MIN_MONTH_BLOCKS if block_unit == BLOCK_MONTH else MIN_QUARTER_BLOCKS


def calendar_block_index(signal_date: date, block_unit: BlockUnit) -> int:
    """Monotonic integer index of the calendar month or quarter containing ``signal_date``.

    Two blocks are calendar-adjacent if and only if ``idx_next == idx_prev + 1``.
    """
    if block_unit == BLOCK_MONTH:
        return signal_date.year * 12 + (signal_date.month - 1)
    return signal_date.year * 4 + (signal_date.month - 1) // 3


def calendar_block_t_ci(
    block_sums: Mapping[int, float],
    block_counts: Mapping[int, int],
) -> tuple[float | None, float | None, float | None]:
    """Mean and 95% calendar-block t-interval with Bartlett lag-1 neighbour term (#352).

    Returns ``(mean, ci_low, ci_high)``. Returns ``(mean, None, None)`` when fewer than 2
    non-empty blocks exist, or ``(None, None, None)`` when total count is 0.
    """
    blocks = sorted(b for b, n in block_counts.items() if n > 0)
    if not blocks:
        return None, None, None
    total_n = sum(block_counts[b] for b in blocks)
    if total_n <= 0:
        return None, None, None
    mean = sum(block_sums[b] for b in blocks) / total_n
    n_blocks = len(blocks)
    if n_blocks < 2:
        return mean, None, None

    residuals = [block_sums[b] - mean * block_counts[b] for b in blocks]
    v0 = sum(e * e for e in residuals)
    v1 = sum(
        residuals[i] * residuals[i + 1]
        for i in range(n_blocks - 1)
        if blocks[i + 1] == blocks[i] + 1
    )
    var = max(v0 + v1, v0)
    se = math.sqrt((n_blocks / (n_blocks - 1)) * var) / total_n
    half_width = t_crit_975(n_blocks - 1) * se
    return mean, mean - half_width, mean + half_width


# --------------------------------------------------------------------------- labels


def derive_market_edge_status(
    *,
    sample_count: int,
    block_count: int,
    block_unit: BlockUnit,
    ci_low: float | None,
    ci_high: float | None,
) -> EdgeStatus:
    """Edge status from calendar-block excess return CI."""
    if (
        sample_count < MIN_SAMPLE_COUNT
        or block_count < min_blocks_for_unit(block_unit)
        or ci_low is None
        or ci_high is None
    ):
        return UNPROVEN
    if ci_low > 0.0:
        return EDGE
    if ci_high < 0.0:
        return NO_EDGE
    return UNPROVEN


def derive_profit_status(
    *,
    sample_count: int,
    block_count: int,
    block_unit: BlockUnit,
    ci_low: float | None,
    ci_high: float | None,
) -> ProfitStatus:
    """Profitability status from calendar-block absolute net return CI (#351)."""
    if (
        sample_count < MIN_SAMPLE_COUNT
        or block_count < min_blocks_for_unit(block_unit)
        or ci_low is None
        or ci_high is None
    ):
        return PROFIT_UNPROVEN
    if ci_low > 0.0:
        return PROFITABLE
    if ci_high < 0.0:
        return LOSING
    return PROFIT_UNPROVEN


def is_info_only(horizon_bars: int) -> bool:
    """60-bar ratings are information-only and never set actionable, badges, or alerts."""
    return horizon_bars == INFO_ONLY_HORIZON


def is_actionable(horizon_bars: int, edge_status: str, profit_status: str) -> bool:
    """True only for 20-bar horizon when both beats random (edge) and makes money (profitable)."""
    return (
        horizon_bars == ACTIONABLE_HORIZON and edge_status == EDGE and profit_status == PROFITABLE
    )


def rating_rng(
    seed: int,
    detector_id: str,
    detector_version: str,
    strategy_id: str,
    direction: str,
    bucket_key: str,
    horizon_bars: int,
    rating_market: str,
) -> np.random.Generator:
    """Per-group deterministic generator for the secondary ``(symbol, ISO week)`` CI (#319)."""
    key = (
        f"mr|{detector_id}|{detector_version}|{strategy_id}|"
        f"{direction}|{bucket_key}|{horizon_bars}|{rating_market}"
    )
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return np.random.default_rng([int(seed), int.from_bytes(digest[:8], "little")])


# --------------------------------------------------------------------------- streaming accumulator


class MarketRatingAcc:
    """Compact running totals for one ``signal_market_ratings`` group.

    Calendar-block sufficient statistics take O(B) memory (at most ~100 floats per group).
    Per-row ``(symbol, ISO week)`` arrays are only kept when ``track_week_clusters=True``
    (strategy-level ``bucket_key='all'`` rollups) for the secondary comparison CI (#352).
    """

    __slots__ = (
        "block_unit",
        "track_week_clusters",
        "sample_count",
        "net_block_sums",
        "net_block_counts",
        "exc_block_sums",
        "exc_block_counts",
        "stock_ret_sum",
        "stock_ret_n",
        "exit_rets",
        "base_rets",
        "clusters",
        "inactive",
        "provisional_count",
    )

    def __init__(self, block_unit: BlockUnit, *, track_week_clusters: bool = False) -> None:
        self.block_unit: BlockUnit = block_unit
        self.track_week_clusters = track_week_clusters
        self.sample_count = 0
        self.net_block_sums: dict[int, float] = {}
        self.net_block_counts: dict[int, int] = {}
        self.exc_block_sums: dict[int, float] = {}
        self.exc_block_counts: dict[int, int] = {}
        self.stock_ret_sum = 0.0
        self.stock_ret_n = 0
        self.exit_rets: array[float] | None = array("d") if track_week_clusters else None
        self.base_rets: array[float] | None = array("d") if track_week_clusters else None
        self.clusters: list[Any] | None = [] if track_week_clusters else None
        self.inactive: set[int] = set()
        self.provisional_count = 0

    def add(
        self,
        *,
        status: str,
        signal_date: date,
        direction: str,
        exit_return_pct: float | None,
        raw_return_pct: float | None,
        fee_bps: float,
        base_ret: float | None,
        week_cluster: Any,
        inactive_ticker_id: int | None = None,
        provisional: bool = False,
    ) -> None:
        if status not in ("hit", "miss", "invalidated"):
            return
        if inactive_ticker_id is not None:
            self.inactive.add(inactive_ticker_id)
        self.provisional_count += provisional
        net_ret = float(exit_return_pct) if exit_return_pct is not None else 0.0
        b_idx = calendar_block_index(signal_date, self.block_unit)
        self.sample_count += 1
        self.net_block_sums[b_idx] = self.net_block_sums.get(b_idx, 0.0) + net_ret
        self.net_block_counts[b_idx] = self.net_block_counts.get(b_idx, 0) + 1

        if base_ret is not None and not math.isnan(base_ret):
            exc = net_ret - base_ret
            self.exc_block_sums[b_idx] = self.exc_block_sums.get(b_idx, 0.0) + exc
            self.exc_block_counts[b_idx] = self.exc_block_counts.get(b_idx, 0) + 1

        # Underlying stock move without sign flip and without costs (#351 req 5).
        signed_gross: float | None = None
        if raw_return_pct is not None:
            signed_gross = float(raw_return_pct)
        elif exit_return_pct is not None:
            signed_gross = float(exit_return_pct) + float(fee_bps) / 100.0
        if signed_gross is not None:
            stock_move = signed_gross if direction == "bullish" else -signed_gross
            self.stock_ret_sum += stock_move
            self.stock_ret_n += 1

        if self.track_week_clusters:
            assert self.exit_rets is not None
            assert self.base_rets is not None
            assert self.clusters is not None
            self.exit_rets.append(net_ret)
            self.base_rets.append(base_ret if base_ret is not None else math.nan)
            self.clusters.append(week_cluster)

    def finalize(
        self,
        *,
        horizon_bars: int,
        n_bootstrap: int,
        rng: np.random.Generator | None = None,
        bucket_key: str = ALL_BUCKET_HASH,
    ) -> dict[str, Any]:
        block_count = len(self.net_block_counts)
        avg_net, net_lo, net_hi = calendar_block_t_ci(self.net_block_sums, self.net_block_counts)
        avg_exc, exc_lo, exc_hi = calendar_block_t_ci(self.exc_block_sums, self.exc_block_counts)
        exc_sample_count = sum(self.exc_block_counts.values())
        exc_block_count = len(self.exc_block_counts)

        edge_status = derive_market_edge_status(
            sample_count=exc_sample_count,
            block_count=exc_block_count,
            block_unit=self.block_unit,
            ci_low=exc_lo,
            ci_high=exc_hi,
        )
        profit_status = derive_profit_status(
            sample_count=self.sample_count,
            block_count=block_count,
            block_unit=self.block_unit,
            ci_low=net_lo,
            ci_high=net_hi,
        )
        actionable = (
            is_actionable(horizon_bars, edge_status, profit_status)
            if bucket_key == ALL_BUCKET_HASH
            else False
        )
        stock_avg = self.stock_ret_sum / self.stock_ret_n if self.stock_ret_n > 0 else None

        week_lo: float | None = None
        week_hi: float | None = None
        if (
            self.track_week_clusters
            and self.sample_count > 0
            and rng is not None
            and self.exit_rets is not None
            and self.base_rets is not None
            and self.clusters is not None
        ):
            base_all = np.frombuffer(self.base_rets, dtype=np.float64)
            if bool((~np.isnan(base_all)).any()):
                ret_arr = np.frombuffer(self.exit_rets, dtype=np.float64)
                zeros = np.zeros_like(ret_arr)
                _, _, _, exc_ci, _ = _cluster_bootstrap(
                    cluster_keys=self.clusters,
                    sig_rets=ret_arr,
                    sig_hits=zeros,
                    base_rets=base_all,
                    base_hits=zeros,
                    n_bootstrap=n_bootstrap,
                    rng=rng,
                )
                if exc_ci is not None:
                    week_lo, week_hi = exc_ci[0], exc_ci[1]

        return {
            "sample_count": self.sample_count,
            "block_count": block_count,
            "block_unit": self.block_unit,
            "avg_excess_return_pct": avg_exc,
            "excess_ci_low": exc_lo,
            "excess_ci_high": exc_hi,
            "avg_net_return_pct": avg_net,
            "net_ci_low": net_lo,
            "net_ci_high": net_hi,
            "stock_avg_return_pct": stock_avg,
            "week_excess_ci_low": week_lo,
            "week_excess_ci_high": week_hi,
            "edge_status": edge_status,
            "profit_status": profit_status,
            "actionable": actionable,
            "inactive_ticker_count": len(self.inactive),
            "provisional_close_count": self.provisional_count,
        }


# --------------------------------------------------------------------------- query & serialization


MarketRatingKey = tuple[str, str, str, str, str, int, str]
# (detector_id, detector_version, strategy_id, direction, bucket_key, horizon_bars, rating_market)


def load_market_ratings(
    db: Session,
    *,
    detector_ids: Iterable[str],
    horizons: Iterable[int],
    rating_markets: Iterable[str],
    bucket_keys: Iterable[str] | None = None,
    strategy_ids: Iterable[str] | None = None,
) -> dict[MarketRatingKey, SignalMarketRating]:
    """Batch-load ``signal_market_ratings`` rows keyed by their 7-part natural PK."""
    dets = set(detector_ids)
    hs = {int(h) for h in horizons}
    mkts = {m.strip().upper() for m in rating_markets if m}
    if not dets or not hs or not mkts:
        return {}
    stmt = select(SignalMarketRating).where(
        SignalMarketRating.detector_id.in_(dets),
        SignalMarketRating.horizon_bars.in_(hs),
        SignalMarketRating.rating_market.in_(mkts),
    )
    if bucket_keys is not None:
        bks = set(bucket_keys)
        if not bks:
            return {}
        stmt = stmt.where(SignalMarketRating.bucket_key.in_(bks))
    if strategy_ids is not None:
        sids = set(strategy_ids)
        if not sids:
            return {}
        stmt = stmt.where(SignalMarketRating.strategy_id.in_(sids))
    rows = db.execute(stmt).scalars().all()
    return {
        (
            r.detector_id,
            r.detector_version,
            r.strategy_id,
            r.direction,
            r.bucket_key,
            int(r.horizon_bars),
            r.rating_market,
        ): r
        for r in rows
    }


def rating_fields_dict(
    row: SignalMarketRating | None,
    *,
    rating_market: str | None,
    horizon_bars: int,
) -> dict[str, Any]:
    """Market-rating fields shared across all API endpoints (#351–#353, #355)."""
    mkt = row.rating_market if row is not None else rating_market
    if row is None:
        return {
            "rating_market": mkt,
            "rating_market_label": market_label(mkt),
            "market_edge_status": UNPROVEN,
            "profit_status": PROFIT_UNPROVEN,
            "actionable": False,
            "info_only": is_info_only(horizon_bars),
            "market_sample_count": None,
            "block_count": None,
            "block_unit": None,
            "market_avg_net_return_pct": None,
            "net_ci_low": None,
            "net_ci_high": None,
            "market_avg_excess_return_pct": None,
            "market_excess_ci_low": None,
            "market_excess_ci_high": None,
            "stock_avg_return_pct": None,
            "market_inactive_ticker_count": None,
            "market_provisional_close_count": None,
        }
    return {
        "rating_market": mkt,
        "rating_market_label": market_label(mkt),
        "market_edge_status": row.edge_status,
        "profit_status": row.profit_status,
        "actionable": bool(row.actionable),
        "info_only": is_info_only(int(row.horizon_bars)),
        "market_sample_count": int(row.sample_count),
        "block_count": int(row.block_count),
        "block_unit": row.block_unit,
        "market_avg_net_return_pct": row.avg_net_return_pct,
        "net_ci_low": row.net_ci_low,
        "net_ci_high": row.net_ci_high,
        "market_avg_excess_return_pct": row.avg_excess_return_pct,
        "market_excess_ci_low": row.excess_ci_low,
        "market_excess_ci_high": row.excess_ci_high,
        "stock_avg_return_pct": row.stock_avg_return_pct,
        "market_inactive_ticker_count": row.inactive_ticker_count,
        "market_provisional_close_count": row.provisional_close_count,
    }


def rating_row_to_item_dict(row: SignalMarketRating) -> dict[str, Any]:
    """Full rating item for detector overview (``GET /api/v1/detectors``)."""
    return {
        "direction": row.direction,
        "rating_market": row.rating_market,
        "rating_market_label": market_label(row.rating_market) or row.rating_market,
        "horizon_bars": int(row.horizon_bars),
        "sample_count": int(row.sample_count),
        "block_count": int(row.block_count),
        "block_unit": row.block_unit,
        "avg_excess_return_pct": row.avg_excess_return_pct,
        "excess_ci_low": row.excess_ci_low,
        "excess_ci_high": row.excess_ci_high,
        "avg_net_return_pct": row.avg_net_return_pct,
        "net_ci_low": row.net_ci_low,
        "net_ci_high": row.net_ci_high,
        "stock_avg_return_pct": row.stock_avg_return_pct,
        "week_excess_ci_low": row.week_excess_ci_low,
        "week_excess_ci_high": row.week_excess_ci_high,
        "market_edge_status": row.edge_status,
        "profit_status": row.profit_status,
        "actionable": bool(row.actionable),
        "info_only": is_info_only(int(row.horizon_bars)),
        "inactive_ticker_count": row.inactive_ticker_count,
        "provisional_close_count": row.provisional_close_count,
    }


__all__ = [
    "ACTIONABLE_HORIZON",
    "ALL_BUCKET_HASH",
    "BLOCK_MONTH",
    "BLOCK_QUARTER",
    "BlockUnit",
    "INFO_ONLY_HORIZON",
    "LOSING",
    "MIN_MONTH_BLOCKS",
    "MIN_QUARTER_BLOCKS",
    "MIN_SAMPLE_COUNT",
    "MarketRatingAcc",
    "MarketRatingKey",
    "PROFITABLE",
    "PROFIT_UNPROVEN",
    "ProfitStatus",
    "block_unit_for_horizon",
    "calendar_block_index",
    "calendar_block_t_ci",
    "derive_market_edge_status",
    "derive_profit_status",
    "is_actionable",
    "is_info_only",
    "load_market_ratings",
    "min_blocks_for_unit",
    "rating_fields_dict",
    "rating_rng",
    "rating_row_to_item_dict",
    "t_crit_975",
]
