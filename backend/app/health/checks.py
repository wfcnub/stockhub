"""Post-sync data-health checks (#193, contract on the issue; ``sync_missed`` from #226).

All checks are read-only and computed on request over the active tickers of one index (or of
every active index):

- ``stale_bars``: tickers whose newest bar is older than the newest bar of their market (other
  listings of the same market traded and were synced, this one was not). A ticker whose last
  ``SUSPENDED_BARS`` stored bars all have zero volume is left out and named in ``detail``: the
  source posts the flat filler bars of suspended names a day late, so they are not a sync gap.
- ``missing_sessions``: tickers with a gap inside their own bar range, against the market's
  trading calendar of the lookback window.
- ``zero_null_ohlc``: bars in the lookback window with a null or non-positive open, high, low
  or close, or a high below the low.
- ``history_rewrites``: stored closes the source later changed by more than
  ``DATA_HEALTH_REWRITE_PCT`` (logged by the sync in ``price_revisions``).
- ``price_spikes`` (#247): tickers with a bar in the lookback window whose close moved more than
  ``SPIKE_PCT`` in one day and gave at least ``SPIKE_REVERSAL`` of that move back on the next bar
  (a bad print or placeholder bar, like TMAS 2023-05-23 in #249). A real unadjusted split does
  not reverse, so it is left to ``python -m app.actions check``. The newest bar has no next bar
  yet and is judged on the next run.
- ``sync_missed``: active indexes whose latest successful sync is older than a trading day's
  bar cutoff, once ``DATA_HEALTH_SYNC_GRACE_MINUTES`` have passed after it. ``count`` is the
  most trading days missed by one index; the samples are index codes.
- ``jobs`` (#360): results of the scheduled server jobs, from their status files (see
  ``app.health.jobs``). Left out while ``JOB_STATUS_DIR`` is empty.

There is no holiday table. The trading calendar for the first two checks is derived from the
bars themselves: a day is a session of a market when at least half of its listings in scope
have a bar that day, so an exchange holiday (nobody has a bar) is never a gap. ``sync_missed``
cannot see a holiday in the data, so it skips weekends and the dates in ``MARKET_HOLIDAYS``.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.health.jobs import needs_attention, read_jobs
from app.macro.series import (
    EXCHANGE_BROAD_INDEX,
    INDEX_LEVEL_SERIES,
    SERIES_BY_CODE,
    MacroSeriesDef,
)
from app.markets import market_code
from app.models import (
    DailyPrice,
    Index,
    IndexTicker,
    MacroObservation,
    MacroSeries,
    PriceCorrectionStatus,
    PriceRescaleReport,
    PriceRevision,
    SyncJob,
    Ticker,
    in_index,
)
from app.sync.market_time import market_cutoff, zone
from app.sync.price_corrections import CORRECTIONS_BY_ID

STATUSES = ("ok", "warn", "fail")
CHECK_IDS = (
    "stale_bars",
    "missing_sessions",
    "zero_null_ohlc",
    "history_rewrites",
    "price_spikes",
    "sync_missed",
    "late_macro_series",
    "obsolete_corrections",
    "dividend_rewrites",
    "jobs",
)
THRESHOLDS: dict[str, dict[str, int]] = {
    "stale_bars": {"warn": 1, "fail": 20},
    "missing_sessions": {"warn": 1, "fail": 10},
    "zero_null_ohlc": {"warn": 1, "fail": 5},
    "history_rewrites": {"warn": 1, "fail": 10},
    "price_spikes": {"warn": 1, "fail": 5},
    # In trading days missed by one index (#226: warn after one, fail after two).
    "sync_missed": {"warn": 1, "fail": 2},
    # Daily macro series more than 1 expected session behind (#356).
    "late_macro_series": {"warn": 1, "fail": 999},
    # Upstream fixed a guarded price defect; warn so the entry can be retired (#350).
    "obsolete_corrections": {"warn": 1, "fail": 999},
    # Dividend rewrites that were needed but not done (#372).
    "dividend_rewrites": {"warn": 1, "fail": 999},
    # Scheduled jobs that need attention (#360): one row can never fail the whole report.
    "jobs": {"warn": 1, "fail": 999},
}
MAX_SAMPLES = 10
# stale_bars skips a ticker whose last this-many stored bars all traded zero volume (suspended).
SUSPENDED_BARS = 20
# A day is a session of a market when at least this share of its listings has a bar.
SESSION_SHARE = 0.5
# sync_missed looks back at most this many trading days.
MAX_MISSED_DAYS = 10
# late_macro_series looks back at most this many calendar days.
MACRO_LOOKBACK_DAYS = 30
# price_spikes: a one-day close move above this percent ...
SPIKE_PCT = 40.0
# ... that the next bar reverses by at least this share of the move (in log terms).
SPIKE_REVERSAL = 0.5
FINISHED_JOB_STATUSES = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class _Listing:
    id: int
    symbol: str
    market: str


def _status(check_id: str, count: int) -> str:
    threshold = THRESHOLDS[check_id]
    if count >= threshold["fail"]:
        return "fail"
    if count >= threshold["warn"]:
        return "warn"
    return "ok"


def _check(
    check_id: str,
    count: int,
    samples: Sequence[str],
    detail: str | None,
    jobs: list[dict] | None = None,
) -> dict:
    return {
        "id": check_id,
        "status": _status(check_id, count),
        "count": count,
        "threshold": dict(THRESHOLDS[check_id]),
        "sample_tickers": list(samples[:MAX_SAMPLES]),
        "detail": detail,
        "jobs": jobs,
    }


def worst(statuses: Iterable[str]) -> str:
    return max(statuses, key=STATUSES.index, default="ok")


def _listings(db: Session, index: Index | None) -> list[_Listing]:
    stmt = select(Ticker.id, Ticker.symbol, Ticker.exchange, Ticker.asset_class).where(
        Ticker.is_active.is_(True)
    )
    if index is not None:
        stmt = stmt.where(in_index(index.id))
    else:
        members = (
            select(IndexTicker.ticker_id)
            .join(Index, Index.id == IndexTicker.index_id)
            .where(Index.is_active.is_(True), IndexTicker.is_active.is_(True))
        )
        stmt = stmt.where(Ticker.id.in_(members))
    rows = db.execute(stmt.order_by(Ticker.symbol)).all()
    return [_Listing(int(i), str(s), market_code(e, a)) for i, s, e, a in rows]


def _sessions(listings: Sequence[_Listing], bars: dict[int, set[date]]) -> dict[str, set[date]]:
    """Per market: the days on which at least SESSION_SHARE of its listings with bars traded."""
    by_market: dict[str, list[int]] = defaultdict(list)
    for listing in listings:
        if bars.get(listing.id):
            by_market[listing.market].append(listing.id)
    out: dict[str, set[date]] = {}
    for market, ids in by_market.items():
        per_day: dict[date, int] = defaultdict(int)
        for tid in ids:
            for d in bars[tid]:
                per_day[d] += 1
        need = max(1, int(len(ids) * SESSION_SHARE + 0.999999))
        out[market] = {d for d, n in per_day.items() if n >= need}
    return out


def _stale_bars(db: Session, listings: Sequence[_Listing]) -> dict:
    ids = [x.id for x in listings]
    last = dict(
        db.execute(
            select(DailyPrice.ticker_id, func.max(DailyPrice.date))
            .where(DailyPrice.ticker_id.in_(ids))
            .group_by(DailyPrice.ticker_id)
        ).all()
    )
    newest: dict[str, date] = {}
    for x in listings:
        d = last.get(x.id)
        if d is not None and (x.market not in newest or d > newest[x.market]):
            newest[x.market] = d
    stale = [
        x
        for x in listings
        if x.market in newest and (last.get(x.id) is None or last[x.id] < newest[x.market])
    ]
    suspended = _suspended_like({x.id for x in stale if last.get(x.id) is not None}, db)
    skipped = sorted(x.symbol for x in stale if x.id in suspended)
    stale = [x for x in stale if x.id not in suspended]
    # Oldest first: those are the ones most worth a look.
    stale.sort(key=lambda x: (last.get(x.id) or date.min, x.symbol))
    parts = []
    if stale:
        markets = ", ".join(f"{m} {d.isoformat()}" for m, d in sorted(newest.items()))
        parts.append(f"{len(stale)} tickers behind their market's newest bar ({markets}).")
    if skipped:
        shown = ", ".join(skipped[:MAX_SAMPLES]) + (", ..." if len(skipped) > MAX_SAMPLES else "")
        parts.append(
            f"{len(skipped)} behind but suspended-like (zero volume on the last "
            f"{SUSPENDED_BARS} bars), not counted: {shown}."
        )
    detail = " ".join(parts) or None
    return _check("stale_bars", len(stale), [x.symbol for x in stale], detail)


def _suspended_like(ids: set[int], db: Session) -> set[int]:
    """Tickers whose last ``SUSPENDED_BARS`` stored bars all have zero (or no) volume."""
    if not ids:
        return set()
    ranked = (
        select(
            DailyPrice.ticker_id,
            DailyPrice.volume,
            func.row_number()
            .over(partition_by=DailyPrice.ticker_id, order_by=DailyPrice.date.desc())
            .label("rn"),
        )
        .where(DailyPrice.ticker_id.in_(ids))
        .subquery()
    )
    rows = db.execute(
        select(
            ranked.c.ticker_id,
            func.count(),
            func.coalesce(func.sum(func.coalesce(ranked.c.volume, 0)), 0),
        )
        .where(ranked.c.rn <= SUSPENDED_BARS)
        .group_by(ranked.c.ticker_id)
    ).all()
    return {int(t) for t, n, vol in rows if n >= SUSPENDED_BARS and vol == 0}


def _window_bars(
    db: Session, listings: Sequence[_Listing], start: date
) -> tuple[dict[int, set[date]], dict[int, int], dict[int, list[tuple[date, float]]]]:
    """Bar dates per ticker since ``start``, the count of malformed bars, and positive closes."""
    ids = [x.id for x in listings]
    bars: dict[int, set[date]] = defaultdict(set)
    bad: dict[int, int] = defaultdict(int)
    closes: dict[int, list[tuple[date, float]]] = defaultdict(list)
    rows = db.execute(
        select(
            DailyPrice.ticker_id,
            DailyPrice.date,
            DailyPrice.open,
            DailyPrice.high,
            DailyPrice.low,
            DailyPrice.close,
        ).where(DailyPrice.ticker_id.in_(ids), DailyPrice.date >= start)
    ).all()
    for tid, d, o, h, lo, c in rows:
        bars[tid].add(d)
        values = (o, h, lo, c)
        if any(v is None or v <= 0 for v in values) or (
            h is not None and lo is not None and h < lo
        ):
            bad[tid] += 1
        if c is not None and c > 0:
            closes[tid].append((d, float(c)))
    return bars, bad, closes


def _missing_sessions(
    listings: Sequence[_Listing], bars: dict[int, set[date]], sessions: dict[str, set[date]]
) -> dict:
    gaps: list[tuple[int, _Listing]] = []
    for x in listings:
        own = bars.get(x.id)
        if not own:
            continue
        first, last = min(own), max(own)
        missing = [d for d in sessions.get(x.market, ()) if first <= d <= last and d not in own]
        if missing:
            gaps.append((len(missing), x))
    gaps.sort(key=lambda g: (-g[0], g[1].symbol))
    detail = None
    if gaps:
        total = sum(n for n, _ in gaps)
        detail = (
            f"{total} missing sessions over {len(gaps)} tickers in the last "
            f"{settings.DATA_HEALTH_LOOKBACK_DAYS} days."
        )
    return _check("missing_sessions", len(gaps), [x.symbol for _, x in gaps], detail)


def _zero_null_ohlc(listings: Sequence[_Listing], bad: dict[int, int]) -> dict:
    hits = sorted(((bad[x.id], x) for x in listings if bad.get(x.id)), key=lambda h: -h[0])
    detail = None
    if hits:
        detail = (
            f"{sum(n for n, _ in hits)} bars with a null or non-positive price, or high < low, "
            f"in the last {settings.DATA_HEALTH_LOOKBACK_DAYS} days."
        )
    return _check("zero_null_ohlc", len(hits), [x.symbol for _, x in hits], detail)


def find_spikes(series: Sequence[tuple[date, float]]) -> list[tuple[date, float]]:
    """(date, percent move) of each bar whose move the next bar reverses (``price_spikes``)."""
    out: list[tuple[date, float]] = []
    ordered = sorted(series)
    for (_, prev), (d, cur), (_, nxt) in zip(ordered, ordered[1:], ordered[2:], strict=False):
        move = cur / prev - 1.0
        if abs(move) * 100.0 <= SPIKE_PCT:
            continue
        there, back = math.log(cur / prev), math.log(nxt / cur)
        if there * back < 0 and abs(back) >= SPIKE_REVERSAL * abs(there):
            out.append((d, move * 100.0))
    return out


def _price_spikes(
    listings: Sequence[_Listing], closes: dict[int, list[tuple[date, float]]]
) -> dict:
    hits: list[tuple[float, _Listing, list[tuple[date, float]]]] = []
    for x in listings:
        spikes = find_spikes(closes.get(x.id, ()))
        if spikes:
            hits.append((max(abs(m) for _, m in spikes), x, spikes))
    hits.sort(key=lambda h: (-h[0], h[1].symbol))
    detail = None
    if hits:
        _, top, spikes = hits[0]
        d, move = max(spikes, key=lambda s: abs(s[1]))
        detail = (
            f"{sum(len(h[2]) for h in hits)} one-day moves over {SPIKE_PCT:g}% that reverse on "
            f"the next bar, in the last {settings.DATA_HEALTH_LOOKBACK_DAYS} days (largest "
            f"{top.symbol} {d.isoformat()} {move:+.1f}%)."
        )
    return _check("price_spikes", len(hits), [h[1].symbol for h in hits], detail)


def _history_rewrites(db: Session, listings: Sequence[_Listing], since: datetime) -> dict:
    by_id = {x.id: x for x in listings}
    pct = settings.DATA_HEALTH_REWRITE_PCT
    change = func.abs(PriceRevision.new_close - PriceRevision.old_close) / func.abs(
        PriceRevision.old_close
    )
    rows = db.execute(
        select(PriceRevision.ticker_id, func.count(), func.max(change))
        .where(
            PriceRevision.ticker_id.in_(list(by_id)),
            PriceRevision.detected_at >= since,
            PriceRevision.old_close != 0,
            change * 100 > pct,
        )
        .group_by(PriceRevision.ticker_id)
    ).all()
    hits = sorted(rows, key=lambda r: (-float(r[2]), by_id[r[0]].symbol))
    detail = None
    if hits:
        detail = (
            f"{sum(int(r[1]) for r in hits)} stored closes changed by more than {pct:g}% in the "
            f"last {settings.DATA_HEALTH_LOOKBACK_DAYS} days (largest "
            f"{max(float(r[2]) for r in hits) * 100:.1f}%)."
        )
    return _check("history_rewrites", len(hits), [by_id[r[0]].symbol for r in hits], detail)


def _cutoff_at(day: date, cutoff: time | None, tz: str) -> datetime:
    """When the bar of local ``day`` became final: the market cutoff, or the end of the day."""
    if cutoff is None:
        return datetime.combine(day + timedelta(days=1), time(0), zone(tz))
    return datetime.combine(day, cutoff, zone(tz))


def missed_trading_days(index: Index, last_ok: datetime | None, now: datetime) -> int | None:
    """Trading days whose bar cutoff (+ grace) has passed with no successful sync after it.

    ``None`` when the index never synced. Capped at ``MAX_MISSED_DAYS``.
    """
    if last_ok is None:
        return None
    tz = index.timezone or "Asia/Jakarta"
    cutoff = market_cutoff(index.exchange, index.asset_class)
    round_the_clock = cutoff is None
    market = market_code(index.exchange, index.asset_class)
    holidays = set(settings.MARKET_HOLIDAYS.get(market, ()))
    grace = timedelta(minutes=settings.DATA_HEALTH_SYNC_GRACE_MINUTES)
    day = now.astimezone(zone(tz)).date()
    missed = 0
    for _ in range(MAX_MISSED_DAYS * 3 + 14):
        if round_the_clock or (day.weekday() < 5 and day not in holidays):
            final_at = _cutoff_at(day, cutoff, tz)
            if final_at + grace <= now:
                if last_ok >= final_at:
                    break
                missed += 1
                if missed >= MAX_MISSED_DAYS:
                    break
        day -= timedelta(days=1)
    return missed


def _sync_missed(db: Session, indexes: Sequence[Index], now: datetime) -> dict:
    last_ok = dict(
        db.execute(
            select(SyncJob.index_id, func.max(SyncJob.completed_at))
            .where(SyncJob.status == "completed", SyncJob.index_id.in_([i.id for i in indexes]))
            .group_by(SyncJob.index_id)
        ).all()
    )
    worst_days = 0
    late: list[tuple[int, str, str]] = []
    for index in indexes:
        last = last_ok.get(index.id)
        missed = missed_trading_days(index, last, now)
        if missed is None:
            late.append((0, index.code, f"{index.code} never synced"))
            worst_days = max(worst_days, THRESHOLDS["sync_missed"]["warn"])
        elif missed:
            last_text = last.isoformat() if last else "never"
            late.append((missed, index.code, f"{index.code} {missed} (last {last_text})"))
            worst_days = max(worst_days, missed)
    late.sort(key=lambda x: (-x[0], x[1]))
    detail = None
    if late:
        detail = "Trading days missed: " + "; ".join(x[2] for x in late) + "."
    return _check("sync_missed", worst_days, [x[1] for x in late], detail)


def last_run_at(db: Session, index: Index | None) -> datetime | None:
    stmt = select(func.max(SyncJob.completed_at)).where(SyncJob.status.in_(FINISHED_JOB_STATUSES))
    if index is not None:
        stmt = stmt.where(SyncJob.index_id == index.id)
    return db.scalar(stmt)


def _prev_weekday(d: date) -> date:
    cur = d - timedelta(days=1)
    while cur.weekday() >= 5:
        cur -= timedelta(days=1)
    return cur


def _expected_macro_date(series_def: MacroSeriesDef, now: datetime) -> date:
    """Latest date expected to be final for a daily macro series at ``now`` (#356)."""
    local_now = now.astimezone(zone(series_def.tz))
    local_today = local_now.date()
    # Crypto trades 7 days a week; bar is final once UTC midnight passes.
    if series_def.code in ("BTC", "ETH"):
        return local_today - timedelta(days=1)
    # FRED daily series (e.g. US10Y) publish on the next US business day.
    if series_def.source == "fred":
        return _prev_weekday(local_today)
    # FX (final_after=None, Europe/London) is final after local midnight.
    if series_def.final_after is None:
        return _prev_weekday(local_today)
    # Fixed-close daily series: today's bar is expected once final_after has passed on a weekday.
    if local_today.weekday() < 5 and local_now.time() >= series_def.final_after:
        return local_today
    return _prev_weekday(local_today)


# Index-level series -> the market whose calendar it follows ("JKSE" -> "IDX").
_LEVEL_SERIES_MARKET: dict[str, str] = {
    INDEX_LEVEL_SERIES[index_code]: market_code(exchange)
    for exchange, index_code in EXCHANGE_BROAD_INDEX.items()
}


def _macro_market(series_def: MacroSeriesDef) -> str | None:
    """Market whose sessions a daily macro series follows; None for FX and crypto."""
    if series_def.code in _LEVEL_SERIES_MARKET:
        return _LEVEL_SERIES_MARKET[series_def.code]
    # US futures, the Nasdaq-100 level, VIX and FRED yields: no bar is expected on a US holiday.
    return "US_EQ" if series_def.tz == "America/New_York" else None


def _recent_market_days(db: Session, start: date) -> dict[str, set[date]]:
    """Per market: days since ``start`` with bars for half as many listings as its fullest day."""
    per_day: dict[str, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    rows = db.execute(
        select(Ticker.exchange, Ticker.asset_class, DailyPrice.date, func.count())
        .join(Ticker, Ticker.id == DailyPrice.ticker_id)
        .where(DailyPrice.date >= start, Ticker.is_active.is_(True))
        .group_by(Ticker.exchange, Ticker.asset_class, DailyPrice.date)
    ).all()
    for exchange, asset_class, day, n in rows:
        per_day[market_code(exchange, asset_class)][day] += int(n)
    return {
        market: {d for d, n in days.items() if n >= max(days.values()) * SESSION_SHARE}
        for market, days in per_day.items()
    }


def _missed_macro_sessions(
    series_def: MacroSeriesDef,
    latest: date | None,
    expected: date,
    market_days: dict[str, set[date]],
) -> int:
    """Sessions after ``latest`` up to ``expected``, capped at ``MAX_MISSED_DAYS``.

    A series that follows a market we hold prices for counts that market's traded days, so an
    exchange holiday never looks late (a price sync that did not run is ``sync_missed``). Other
    series count weekdays outside ``MARKET_HOLIDAYS``; crypto counts every day.
    """
    if latest is None:
        return MAX_MISSED_DAYS
    market = _macro_market(series_def)
    traded = market_days.get(market) if market else None
    holidays = set(settings.MARKET_HOLIDAYS.get(market, ())) if market else set()
    every_day = series_def.code in ("BTC", "ETH")
    missed = 0
    day = max(latest, expected - timedelta(days=MACRO_LOOKBACK_DAYS)) + timedelta(days=1)
    while day <= expected and missed < MAX_MISSED_DAYS:
        if traded is not None:
            missed += day in traded
        elif every_day or (day.weekday() < 5 and day not in holidays):
            missed += 1
        day += timedelta(days=1)
    return missed


def _late_macro_series(db: Session, now: datetime) -> dict:
    """Warn when a stored daily macro series is more than 1 expected session behind (#356)."""
    rows = db.execute(
        select(MacroSeries.code, func.max(MacroObservation.date))
        .outerjoin(MacroObservation, MacroObservation.series_id == MacroSeries.id)
        .where(MacroSeries.frequency == "daily")
        .group_by(MacroSeries.code)
        .order_by(MacroSeries.code)
    ).all()
    market_days = (
        _recent_market_days(db, now.date() - timedelta(days=MACRO_LOOKBACK_DAYS)) if rows else {}
    )
    late: list[tuple[int, str, str]] = []
    for code, latest in rows:
        series_def = SERIES_BY_CODE.get(code)
        if series_def is None or series_def.frequency != "daily":
            continue
        missed = _missed_macro_sessions(
            series_def, latest, _expected_macro_date(series_def, now), market_days
        )
        if missed > 1:
            latest_text = latest.isoformat() if latest is not None else "none"
            late.append((missed, code, f"{code} {missed} (latest {latest_text})"))
    late.sort(key=lambda x: (-x[0], x[1]))
    detail = None
    if late:
        detail = "Sessions behind: " + "; ".join(x[2] for x in late[:MAX_SAMPLES]) + "."
    return _check("late_macro_series", len(late), [x[1] for x in late], detail)


def _obsolete_corrections(db: Session, index: Index | None) -> dict:
    """Versioned price corrections whose upstream defect has disappeared (#350)."""
    rows = db.scalars(
        select(PriceCorrectionStatus)
        .where(PriceCorrectionStatus.status == "obsolete")
        .order_by(PriceCorrectionStatus.correction_id)
    ).all()
    if index is not None:
        index_exchange = index.exchange.upper()
        matched = [
            (row, CORRECTIONS_BY_ID[row.correction_id])
            for row in rows
            if row.correction_id in CORRECTIONS_BY_ID
            and CORRECTIONS_BY_ID[row.correction_id].exchange.upper() == index_exchange
        ]
    else:
        matched = [
            (row, CORRECTIONS_BY_ID[row.correction_id])
            for row in rows
            if row.correction_id in CORRECTIONS_BY_ID
        ]
    samples = [corr.symbol for _, corr in matched]
    detail = (
        "; ".join(
            f"{corr.symbol} ({corr.id}: {row.detail or 'upstream fixed'})"
            for row, corr in matched[:MAX_SAMPLES]
        )
        if matched
        else None
    )
    return _check("obsolete_corrections", len(matched), samples, detail)


def _dividend_rewrites(db: Session, listings: Sequence[Any]) -> dict:
    """Listings with a dividend price step that was reported instead of rewritten (#372)."""
    by_id = {listing.id: listing for listing in listings}
    rows = db.execute(
        select(PriceRescaleReport.ticker_id, PriceRescaleReport.ex_date, PriceRescaleReport.reason)
        .where(PriceRescaleReport.ticker_id.in_(by_id))
        .order_by(PriceRescaleReport.ex_date.desc())
    ).all()
    samples = list(dict.fromkeys(by_id[r.ticker_id].symbol for r in rows))
    detail = "; ".join(
        f"{by_id[t].symbol}: {reason} at {ex_date}" for t, ex_date, reason in rows[:MAX_SAMPLES]
    )
    return _check("dividend_rewrites", len(samples), samples, detail or None)


def run_data_checks(db: Session, index: Index | None = None, now: datetime | None = None) -> dict:
    """The ``GET /health/data`` body for one index, or every active index when ``None``."""
    now = now or datetime.now(timezone.utc)
    if index is not None:
        indexes = [index]
    else:
        indexes = list(
            db.scalars(select(Index).where(Index.is_active.is_(True)).order_by(Index.code))
        )
    listings = _listings(db, index) if indexes else []
    start = now.date() - timedelta(days=settings.DATA_HEALTH_LOOKBACK_DAYS)
    if listings:
        bars, bad, closes = _window_bars(db, listings, start)
        checks = [
            _stale_bars(db, listings),
            _missing_sessions(listings, bars, _sessions(listings, bars)),
            _zero_null_ohlc(listings, bad),
            _history_rewrites(
                db, listings, now - timedelta(days=settings.DATA_HEALTH_LOOKBACK_DAYS)
            ),
            _price_spikes(listings, closes),
        ]
    else:
        checks = [
            _check(c, 0, [], None)
            for c in CHECK_IDS
            if c
            not in (
                "sync_missed",
                "late_macro_series",
                "obsolete_corrections",
                "dividend_rewrites",
                "jobs",
            )
        ]
    checks.append(_sync_missed(db, indexes, now))
    checks.append(_late_macro_series(db, now))
    checks.append(_obsolete_corrections(db, index))
    checks.append(_dividend_rewrites(db, listings))
    if settings.JOB_STATUS_DIR:
        rows = read_jobs(settings.JOB_STATUS_DIR, now)
        checks.append(_check("jobs", sum(map(needs_attention, rows)), [], None, rows))
    return {
        "generated_at": now,
        "last_run_at": last_run_at(db, index),
        "index": index.code if index is not None else None,
        "status": worst(c["status"] for c in checks),
        "checks": checks,
    }


def prune_revisions(db: Session, now: datetime | None = None) -> int:
    """Delete ``price_revisions`` older than ``DATA_HEALTH_RETENTION_DAYS``; returns the count."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=settings.DATA_HEALTH_RETENTION_DAYS)
    result: Any = db.execute(delete(PriceRevision).where(PriceRevision.detected_at < cutoff))
    db.commit()
    return int(result.rowcount or 0)
