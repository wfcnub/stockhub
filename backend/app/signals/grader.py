"""Generic signal outcome grader implementing SIGNAL_HISTORY.md v0.2 rules (#132)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from app.detectors.base import DEFAULT_HORIZONS, Direction, MarketBar

OutcomeStatus = Literal["pending", "hit", "miss", "invalidated"]

DEFAULT_FEE_BPS: float = 40.0
MARKET_FEE_BPS: Mapping[str, float] = {
    "JCI": 40.0,
    "IDX": 40.0,
}

ALL_BUCKET_HASH: str = "all"


def get_market_fee_bps(index_code: str | None) -> float:
    """Return round-trip trading fee in basis points for a market/index."""
    if not index_code:
        return DEFAULT_FEE_BPS
    return MARKET_FEE_BPS.get(index_code.strip().upper(), DEFAULT_FEE_BPS)


def compute_bucket_hash(bucket: Mapping[str, str]) -> str:
    """Deterministic hash of a similarity bucket dict (`'all'` when empty)."""
    if not bucket:
        return ALL_BUCKET_HASH
    payload = json.dumps(dict(bucket), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class GradedOutcome:
    """Outcome grade for one signal at one trading-bar horizon."""

    horizon_bars: int
    status: OutcomeStatus
    raw_return_pct: float | None
    net_return_pct: float | None
    exit_return_pct: float | None
    exit_bar: int | None
    fee_bps: float
    mfe_pct: float | None
    mae_pct: float | None
    bars_to_invalidation: int | None
    target_hit: bool | None
    bars_to_target: int | None
    resolved_at: datetime | None


def _signed_pct(entry_price: float, price: float, direction: Direction) -> float:
    sign = 1.0 if direction == "bullish" else -1.0
    return sign * ((price - entry_price) / entry_price) * 100.0


def grade_signal_horizon(
    *,
    bars: Sequence[MarketBar],
    signal_index: int,
    direction: Direction,
    entry_price: float,
    invalidation_level: float | None,
    target_level: float | None,
    horizon_bars: int,
    fee_bps: float = DEFAULT_FEE_BPS,
    invalidation_rule: Literal["close_beyond_level", "none"] = "close_beyond_level",
    now: datetime | None = None,
) -> GradedOutcome:
    """Grade one signal over ``horizon_bars`` trading bars per SIGNAL_HISTORY.md v0.2.

    Rules:
    - ``invalidated``: a **close** strictly beyond ``invalidation_level`` on or before bar H
      (below for bullish, above for bearish). Wicks do not invalidate.
    - ``exit_return_pct``: net return at the invalidation-bar close for ``invalidated``,
      or bar-H net return for ``hit`` / ``miss``.
    - ``net_return_pct``: bar-H research return (``raw_return_pct - fee_bps / 100``), populated
      whenever bar H has elapsed (including for invalidated signals).
    - ``mfe_pct`` / ``mae_pct``: signed intrabar high/low excursions over bars ``1..min(H, avail)``.
    - ``hit``: not invalidated through bar H and ``net_return_pct > 0`` at bar H.
    - ``miss``: not invalidated through bar H and ``net_return_pct <= 0`` at bar H.
    - ``pending``: fewer than H bars elapsed and not invalidated.
    """
    if entry_price <= 0.0:
        raise ValueError(f"entry_price must be positive, got {entry_price}")
    if horizon_bars < 1:
        raise ValueError(f"horizon_bars must be >= 1, got {horizon_bars}")

    fee_pct = fee_bps / 100.0
    available = len(bars) - 1 - signal_index
    window_end = min(horizon_bars, max(0, available))
    resolved_ts = now if now is not None else datetime.now(timezone.utc)

    bars_to_invalidation: int | None = None
    invalidation_close: float | None = None
    bars_to_target: int | None = None

    mfe_pct: float | None = None
    mae_pct: float | None = None

    for k in range(1, window_end + 1):
        bar = bars[signal_index + k]

        # Directional intraday excursions (high/low only for MFE/MAE)
        if direction == "bullish":
            fav = ((bar.high - entry_price) / entry_price) * 100.0
            adv = ((bar.low - entry_price) / entry_price) * 100.0
        else:
            fav = ((entry_price - bar.low) / entry_price) * 100.0
            adv = ((entry_price - bar.high) / entry_price) * 100.0

        mfe_pct = fav if mfe_pct is None else max(mfe_pct, fav)
        mae_pct = adv if mae_pct is None else min(mae_pct, adv)

        # Target check (only prior to invalidation)
        if target_level is not None and bars_to_target is None and bars_to_invalidation is None:
            if (direction == "bullish" and bar.high >= target_level) or (
                direction == "bearish" and bar.low <= target_level
            ):
                bars_to_target = k

        # Directional close-based invalidation (wicks do not invalidate)
        if (
            invalidation_rule != "none"
            and invalidation_level is not None
            and bars_to_invalidation is None
        ):
            breached = (
                bar.close < invalidation_level
                if direction == "bullish"
                else bar.close > invalidation_level
            )
            if breached:
                bars_to_invalidation = k
                invalidation_close = bar.close

    has_horizon_bar = available >= horizon_bars
    raw_return_pct: float | None = None
    net_return_pct: float | None = None
    if has_horizon_bar:
        horizon_close = bars[signal_index + horizon_bars].close
        raw_return_pct = _signed_pct(entry_price, horizon_close, direction)
        net_return_pct = raw_return_pct - fee_pct

    if bars_to_invalidation is not None and invalidation_close is not None:
        exit_raw = _signed_pct(entry_price, invalidation_close, direction)
        exit_return_pct = exit_raw - fee_pct
        target_hit: bool | None = None if target_level is None else (bars_to_target is not None)
        return GradedOutcome(
            horizon_bars=horizon_bars,
            status="invalidated",
            raw_return_pct=raw_return_pct,
            net_return_pct=net_return_pct,
            exit_return_pct=exit_return_pct,
            exit_bar=bars_to_invalidation,
            fee_bps=fee_bps,
            mfe_pct=mfe_pct,
            mae_pct=mae_pct,
            bars_to_invalidation=bars_to_invalidation,
            target_hit=target_hit,
            bars_to_target=bars_to_target,
            resolved_at=resolved_ts,
        )

    if not has_horizon_bar:
        return GradedOutcome(
            horizon_bars=horizon_bars,
            status="pending",
            raw_return_pct=None,
            net_return_pct=None,
            exit_return_pct=None,
            exit_bar=None,
            fee_bps=fee_bps,
            mfe_pct=None,
            mae_pct=None,
            bars_to_invalidation=None,
            target_hit=None,
            bars_to_target=None,
            resolved_at=None,
        )

    assert net_return_pct is not None
    status: OutcomeStatus = "hit" if net_return_pct > 0.0 else "miss"
    target_hit = None if target_level is None else (bars_to_target is not None)
    return GradedOutcome(
        horizon_bars=horizon_bars,
        status=status,
        raw_return_pct=raw_return_pct,
        net_return_pct=net_return_pct,
        exit_return_pct=net_return_pct,
        exit_bar=horizon_bars,
        fee_bps=fee_bps,
        mfe_pct=mfe_pct,
        mae_pct=mae_pct,
        bars_to_invalidation=None,
        target_hit=target_hit,
        bars_to_target=bars_to_target,
        resolved_at=resolved_ts,
    )


def grade_signal_horizons(
    *,
    bars: Sequence[MarketBar],
    signal_index: int,
    direction: Direction,
    entry_price: float,
    invalidation_level: float | None,
    target_level: float | None,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    fee_bps: float = DEFAULT_FEE_BPS,
    invalidation_rule: Literal["close_beyond_level", "none"] = "close_beyond_level",
    now: datetime | None = None,
) -> list[GradedOutcome]:
    """Grade one signal across all requested trading-bar horizons."""
    return [
        grade_signal_horizon(
            bars=bars,
            signal_index=signal_index,
            direction=direction,
            entry_price=entry_price,
            invalidation_level=invalidation_level,
            target_level=target_level,
            horizon_bars=h,
            fee_bps=fee_bps,
            invalidation_rule=invalidation_rule,
            now=now,
        )
        for h in horizons
    ]
