"""Market-time helpers: when is a daily bar final (#141).

Each listing has an IANA timezone (``tickers.timezone``, #140). A daily bar is dated in that
timezone (yfinance returns the exchange-local date), so finality is decided on the local clock:

- Exchange-traded listings: a bar is final once its local day is over, or on the same local day
  after the market's cutoff (close plus a margin for the closing auction and feed delay).
  Cutoffs are local wall-clock times, so daylight-saving changes (New York) are handled by
  ``zoneinfo`` and need no special case.
- 24-hour assets (``crypto``, ``fx``) have no close: a bar is final only after its day ended
  in the listing's timezone (UTC for Yahoo crypto, Europe/London for Yahoo FX).
- Unknown markets fall back to the 24-hour rule, which is the safe side (never stores a bar
  that may still change).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

from app.config import settings
from app.markets import market_code

# Kept for backward compatibility: IDX has no daylight saving.
WIB = timezone(timedelta(hours=7), "WIB")
DEFAULT_TIMEZONE = "Asia/Jakarta"

# Asset classes that trade around the clock: no same-day cutoff.
ROUND_THE_CLOCK: frozenset[str] = frozenset({"crypto", "fx"})


def now_wib() -> datetime:
    return datetime.now(WIB)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


@lru_cache(maxsize=64)
def zone(name: str | None) -> ZoneInfo:
    """``ZoneInfo`` for an IANA name; unknown or empty names raise ``ValueError``."""
    if not name:
        raise ValueError("empty timezone name")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown timezone {name!r}") from exc


def bar_final_after() -> time:
    """IDX cutoff (``SYNC_BAR_FINAL_AFTER``), kept for callers of the pre-#141 API."""
    return time.fromisoformat(settings.SYNC_BAR_FINAL_AFTER)


def market_cutoff(exchange: str | None, asset_class: str | None = "equity") -> time | None:
    """Local time after which today's bar is final, or ``None`` for the 24-hour rule."""
    if (asset_class or "").lower() in ROUND_THE_CLOCK:
        return None
    market = market_code(exchange, asset_class)
    if market == "IDX":
        override = settings.MARKET_BAR_FINAL_AFTER.get("IDX")
        return time.fromisoformat(override) if override else bar_final_after()
    raw = settings.MARKET_BAR_FINAL_AFTER.get(market)
    return time.fromisoformat(raw) if raw else None


def is_bar_final(
    bar_date: date,
    now: datetime,
    final_after: time | None = None,
    tz: str | None = None,
    *,
    round_the_clock: bool = False,
) -> bool:
    """True if the daily bar dated ``bar_date`` (local to ``tz``) can no longer change.

    Without ``tz`` this is the IDX rule (Asia/Jakarta, cutoff ``final_after`` or
    ``SYNC_BAR_FINAL_AFTER``), as before #141. With ``round_the_clock`` there is no same-day
    cutoff. ``now`` must be timezone-aware.
    """
    local_now = now.astimezone(zone(tz) if tz else WIB)
    today = local_now.date()
    if bar_date < today:
        return True
    if bar_date > today or round_the_clock:
        return False
    return local_now.time() >= (final_after or bar_final_after())


def is_listing_bar_final(
    bar_date: date,
    now: datetime,
    *,
    exchange: str | None,
    asset_class: str | None,
    tz: str | None,
) -> bool:
    """`is_bar_final` with the cutoff and timezone of one listing."""
    cutoff = market_cutoff(exchange, asset_class)
    return is_bar_final(
        bar_date,
        now,
        cutoff,
        tz or DEFAULT_TIMEZONE,
        round_the_clock=cutoff is None,
    )


def local_today(now: datetime, tz: str | None) -> date:
    return now.astimezone(zone(tz or DEFAULT_TIMEZONE)).date()


def drop_unfinished_bars(
    df: pd.DataFrame,
    now: datetime,
    final_after: time | None = None,
    *,
    exchange: str | None = None,
    asset_class: str | None = None,
    tz: str | None = None,
) -> pd.DataFrame:
    """Remove bars that may still change (today's bar before the cutoff, or future dates).

    With ``exchange``/``asset_class``/``tz`` the listing's rule is used; without them the IDX
    rule (as before #141).
    """
    if df.empty or "Date" not in df.columns:
        return df
    if exchange is None and asset_class is None and tz is None:
        mask = [is_bar_final(d, now, final_after) for d in df["Date"]]
    else:
        mask = [
            is_listing_bar_final(d, now, exchange=exchange, asset_class=asset_class, tz=tz)
            for d in df["Date"]
        ]
    return df.loc[mask]
