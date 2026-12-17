"""Sync macro and cross-asset series into ``macro_observations`` (#143).

Each run re-reads a window before the newest stored observation (``MACRO_REFETCH_DAYS``, or 100
days for monthly series) so late revisions are picked up; rows are upserted and only rows whose
value changed count as written. One series failing never stops the others.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Optional

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.macro.series import SERIES, MacroSeriesDef, get_series
from app.models.macro import MacroObservation, MacroSeries
from app.sync.market_time import is_bar_final, local_today, now_utc, zone

if TYPE_CHECKING:
    from app.tools.yfinance import YahooIntraday

logger = logging.getLogger(__name__)

# (yahoo symbol, start ISO, end ISO exclusive) -> frame with Date and Close
FetchYahoo = Callable[[str, str, str], pd.DataFrame]
# (fred series id, start ISO) -> [(date, value)]
FetchFred = Callable[[str, str], list[tuple[date, float]]]
# (yahoo symbol, start ISO, end ISO exclusive) -> last regular-market quote and hourly closes
FetchIntraday = Callable[[str, str, str], "YahooIntraday"]

MONTHLY_REFETCH_DAYS = 100
_UPSERT_CHUNK = 1000


def _default_fetch_yahoo(symbol: str, start: str, end: str) -> pd.DataFrame:
    from app.tools.yfinance import download_stock_data

    return download_stock_data(symbol, start, end, "")


def _default_fetch_intraday(symbol: str, start: str, end: str) -> YahooIntraday:
    from app.tools.yfinance import fetch_intraday

    return fetch_intraday(symbol, start, end)


def _default_fetch_fred(series_id: str, start: str) -> list[tuple[date, float]]:
    from app.tools.fred import fetch_fred_series

    return fetch_fred_series(series_id, start)


@dataclass
class SeriesResult:
    code: str
    written: int = 0
    latest_date: Optional[date] = None
    error: Optional[str] = None


def _latest_final_day(d: MacroSeriesDef, now: datetime) -> date:
    """The newest trading day whose daily bar is final at ``now``."""
    round_the_clock = d.final_after is None
    day = local_today(now, d.tz)
    while not is_bar_final(day, now, d.final_after, d.tz, round_the_clock=round_the_clock) or (
        not d.trades_weekends and day.weekday() >= 5
    ):
        day -= timedelta(days=1)
    return day


class MacroSyncService:
    def __init__(
        self,
        db: Session,
        *,
        fetch_yahoo: Optional[FetchYahoo] = None,
        fetch_fred: Optional[FetchFred] = None,
        fetch_intraday: Optional[FetchIntraday] = None,
        now: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.db = db
        self.fetch_yahoo = fetch_yahoo or _default_fetch_yahoo
        self.fetch_intraday = fetch_intraday or _default_fetch_intraday
        self.fetch_fred = fetch_fred or _default_fetch_fred
        self.now = now or now_utc

    def ensure_series(self, defs: Iterable[MacroSeriesDef] = SERIES) -> dict[str, MacroSeries]:
        """Insert or update the ``macro_series`` rows from the code registry."""
        rows = {r.code: r for r in self.db.scalars(select(MacroSeries))}
        for d in defs:
            row = rows.get(d.code)
            if row is None:
                row = MacroSeries(code=d.code, is_active=True)
                self.db.add(row)
                rows[d.code] = row
            row.name = d.name
            row.source = d.source
            row.source_symbol = d.source_symbol
            row.unit = d.unit
            row.frequency = d.frequency
        self.db.flush()
        return rows

    def _start(self, row: MacroSeries, d: MacroSeriesDef, start: Optional[str], full: bool) -> str:
        if not full:
            last = self.db.scalar(
                select(func.max(MacroObservation.date)).where(MacroObservation.series_id == row.id)
            )
            if last is not None:
                days = (
                    MONTHLY_REFETCH_DAYS
                    if d.frequency == "monthly"
                    else settings.MACRO_REFETCH_DAYS
                )
                return (last - timedelta(days=days)).isoformat()
        return start or settings.MACRO_DEFAULT_START_DATE

    def _observations(self, d: MacroSeriesDef, start: str) -> list[tuple[date, float]]:
        if d.source == "fred":
            return list(self.fetch_fred(d.source_symbol, start))
        now = self.now()
        end = (local_today(now, d.tz) + timedelta(days=1)).isoformat()
        frame = self.fetch_yahoo(d.source_symbol, start, end)
        out: list[tuple[date, float]] = []
        if frame is None or frame.empty:
            return out
        round_the_clock = d.final_after is None
        bars: list[tuple[date, Optional[float]]] = []
        for bar_date, close in zip(frame["Date"], frame["Close"]):
            bar_d = bar_date.date() if isinstance(bar_date, datetime) else bar_date
            ok = close is not None and not pd.isna(close) and math.isfinite(float(close))
            bars.append((bar_d, float(close) if ok else None))
        bars.sort(key=lambda b: b[0])
        target = _latest_final_day(d, now) if d.frequency == "daily" else None
        final_bars = [
            (bar_d, close)
            for bar_d, close in bars
            if is_bar_final(bar_d, now, d.final_after, d.tz, round_the_clock=round_the_clock)
        ]
        target_status = "missing"
        for bar_d, close in final_bars:
            if close is None:
                if bar_d == target:
                    target_status = "blank"
                    continue  # handled below: Yahoo blanks the newest close overnight (#254, #356)
                logger.warning(
                    "Macro series %s: %s has no close from Yahoo; skipped", d.code, bar_d
                )
                continue
            if bar_d == target:
                target_status = "present"
            out.append((bar_d, close))
        if target is not None and target_status != "present":
            filled = self._fill_newest(d, target, was_blank=(target_status == "blank"))
            if filled is not None:
                out.append(filled)
        return out

    def _fill_newest(
        self, d: MacroSeriesDef, target: date, *, was_blank: bool
    ) -> Optional[tuple[date, float]]:
        """Recover the newest final daily close that Yahoo blanked or dropped (#254, #356).

        Overnight Yahoo turns the newest daily close into NaN (and with ``auto_adjust`` drops
        the row). For fixed-close series (``final_after`` set), the close is read from
        ``history_metadata.regularMarketPrice`` when ``regularMarketTime`` falls on ``target``
        before the cutoff, else from the last hourly bar on ``target`` before the cutoff. For
        round-the-clock series (crypto, FX; ``final_after`` is ``None``), only the last hourly
        close of ``target`` is used, and only when the day's final hour (23:xx local) is present
        so an unfinished day is never stored.
        """
        try:
            intra = self.fetch_intraday(
                d.source_symbol,
                (target - timedelta(days=4)).isoformat(),
                (target + timedelta(days=1)).isoformat(),
            )
        except Exception as exc:
            logger.warning(
                "Macro series %s: intraday fetch for %s failed: %s: %s",
                d.code,
                target,
                type(exc).__name__,
                exc,
            )
            return None
        tz = zone(d.tz)
        cutoff = d.final_after

        if cutoff is not None:

            def in_session(ts: datetime) -> bool:
                local = ts.astimezone(tz)
                return local.date() == target and local.time() < cutoff

            if (
                intra.market_price is not None
                and intra.market_time is not None
                and in_session(intra.market_time)
            ):
                value, source = intra.market_price, "regularMarketPrice"
            else:
                same_day = [(ts, c) for ts, c in intra.hourly if in_session(ts)]
                if not same_day:
                    if was_blank:
                        logger.warning(
                            "Macro series %s: %s has no close from Yahoo and no same-day quote; "
                            "skipped",
                            d.code,
                            target,
                        )
                    return None  # a missing row with no same-day quote is a holiday
                value, source = max(same_day)[1], "last 1h close"
        else:
            same_day = [(ts, c) for ts, c in intra.hourly if ts.astimezone(tz).date() == target]
            if not same_day:
                if was_blank:
                    logger.warning(
                        "Macro series %s: %s has no close from Yahoo and no same-day quote; "
                        "skipped",
                        d.code,
                        target,
                    )
                return None  # a missing row with no hourly prices is a holiday
            last_ts, value = max(same_day)
            if last_ts.astimezone(tz).hour != 23:
                logger.warning(
                    "Macro series %s: %s hourly bars end at %s (no final hour); skipped",
                    d.code,
                    target,
                    last_ts.astimezone(tz).strftime("%H:%M"),
                )
                return None
            source = "last 1h close"

        logger.warning(
            "Macro series %s: %s daily close %s from Yahoo; filled %.6g from %s",
            d.code,
            target,
            "blank" if was_blank else "missing",
            value,
            source,
        )
        return (target, value)

    def _upsert(self, series_id: int, obs: Sequence[tuple[date, float]]) -> int:
        rows = list(
            {day: {"series_id": series_id, "date": day, "value": v} for day, v in obs}.values()
        )
        table = MacroObservation.__table__
        written = 0
        for i in range(0, len(rows), _UPSERT_CHUNK):
            stmt = insert(MacroObservation).values(rows[i : i + _UPSERT_CHUNK])
            upsert = stmt.on_conflict_do_update(
                index_elements=[table.c.series_id, table.c.date],
                set_={"value": stmt.excluded.value, "fetched_at": func.now()},
                where=table.c.value.is_distinct_from(stmt.excluded.value),
            ).returning(table.c.date)
            written += len(self.db.scalars(upsert).all())
        return written

    def sync_series(
        self, code: str, *, start: Optional[str] = None, full: bool = False
    ) -> SeriesResult:
        d = get_series(code)
        row = self.ensure_series([d])[d.code]
        result = SeriesResult(code=d.code)
        try:
            obs = self._observations(d, self._start(row, d, start, full))
            if not obs:
                raise LookupError(f"no observations from {d.source} for {d.source_symbol}")
            result.written = self._upsert(row.id, obs)
            result.latest_date = max(day for day, _ in obs)
            row.last_synced_at = self.now()
            row.last_error = None
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            result.error = f"{type(exc).__name__}: {exc}"[:200]
            row = self.ensure_series([d])[d.code]
            row.last_error = result.error
            self.db.commit()
            logger.warning("Macro series %s failed: %s", d.code, result.error)
        return result

    def sync_all(
        self,
        codes: Optional[Sequence[str]] = None,
        *,
        start: Optional[str] = None,
        full: bool = False,
    ) -> list[SeriesResult]:
        self.ensure_series()
        self.db.commit()
        wanted = [get_series(c).code for c in codes] if codes else [s.code for s in SERIES]
        active = {r.code for r in self.db.scalars(select(MacroSeries).where(MacroSeries.is_active))}
        return [
            self.sync_series(code, start=start, full=full)
            for code in wanted
            if codes or code in active
        ]
