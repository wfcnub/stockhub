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
from typing import Optional

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.macro.series import SERIES, MacroSeriesDef, get_series
from app.models.macro import MacroObservation, MacroSeries
from app.sync.market_time import is_bar_final, local_today, now_utc

logger = logging.getLogger(__name__)

# (yahoo symbol, start ISO, end ISO exclusive) -> frame with Date and Close
FetchYahoo = Callable[[str, str, str], pd.DataFrame]
# (fred series id, start ISO) -> [(date, value)]
FetchFred = Callable[[str, str], list[tuple[date, float]]]

MONTHLY_REFETCH_DAYS = 100
_UPSERT_CHUNK = 1000


def _default_fetch_yahoo(symbol: str, start: str, end: str) -> pd.DataFrame:
    from app.tools.yfinance import download_stock_data

    return download_stock_data(symbol, start, end, "")


def _default_fetch_fred(series_id: str, start: str) -> list[tuple[date, float]]:
    from app.tools.fred import fetch_fred_series

    return fetch_fred_series(series_id, start)


@dataclass
class SeriesResult:
    code: str
    written: int = 0
    latest_date: Optional[date] = None
    error: Optional[str] = None


class MacroSyncService:
    def __init__(
        self,
        db: Session,
        *,
        fetch_yahoo: Optional[FetchYahoo] = None,
        fetch_fred: Optional[FetchFred] = None,
        now: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.db = db
        self.fetch_yahoo = fetch_yahoo or _default_fetch_yahoo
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
        for bar_date, close in zip(frame["Date"], frame["Close"]):
            if close is None or pd.isna(close) or not math.isfinite(float(close)):
                continue
            bar_d = bar_date.date() if isinstance(bar_date, datetime) else bar_date
            if not is_bar_final(
                bar_d, now, d.final_after, d.tz, round_the_clock=d.final_after is None
            ):
                continue  # today's bar is still moving; a later run stores it
            out.append((bar_d, float(close)))
        return out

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
