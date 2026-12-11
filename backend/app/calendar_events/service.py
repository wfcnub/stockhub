"""Store and read calendar events (#282).

Rows are append-only in the sense that matters for look-ahead: a stored date is never edited.
When a source moves a not-yet-passed date, the old row is superseded (``superseded_at``) and the
new date is added with its own ``first_seen_at``. Past events and events that were reported are
never superseded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.calendar_events import sources
from app.models import CalendarEvent, Ticker

log = logging.getLogger(__name__)

CENTRAL_BANK_KINDS = ("fomc", "boj", "bi_rdg")

# (starts_on, event_date, status) as a source reports it.
Item = tuple[date | None, date, str]


def store_events(
    db: Session,
    *,
    kind: str,
    ticker_id: int | None,
    items: Iterable[Item],
    source: str,
    source_url: str | None,
    now: datetime,
) -> tuple[int, int]:
    """Bring one (kind, ticker) series in line with a source; returns (added, superseded).

    The caller commits. An empty ``items`` changes nothing: a failed or empty fetch must not
    retire known dates.
    """
    wanted = {event_date: (starts_on, status) for starts_on, event_date, status in items}
    if not wanted:
        return 0, 0
    stmt = select(CalendarEvent).where(CalendarEvent.kind == kind)
    stmt = stmt.where(
        CalendarEvent.ticker_id.is_(None)
        if ticker_id is None
        else CalendarEvent.ticker_id == ticker_id
    )
    existing = {row.event_date: row for row in db.scalars(stmt)}
    added = superseded = 0
    for event_date, (starts_on, status) in wanted.items():
        row = existing.get(event_date)
        if row is None:
            db.add(
                CalendarEvent(
                    kind=kind,
                    ticker_id=ticker_id,
                    event_date=event_date,
                    starts_on=starts_on,
                    status=status,
                    source=source,
                    source_url=source_url,
                    first_seen_at=now,
                    last_seen_at=now,
                )
            )
            added += 1
            continue
        row.last_seen_at = now
        row.superseded_at = None
        if row.status != "reported":
            row.status = status
    today = now.date()
    for event_date, row in existing.items():
        if (
            event_date not in wanted
            and event_date >= today
            and row.status == "scheduled"
            and row.superseded_at is None
        ):
            row.superseded_at = now
            superseded += 1
    db.flush()
    return added, superseded


@dataclass
class SyncResult:
    added: int = 0
    superseded: int = 0
    synced: int = 0  # kinds or tickers fetched
    skipped: int = 0
    no_data: int = 0  # tickers Yahoo has no earnings dates for (#297): empty, not a failure
    refetched_known: int = 0  # fetched tickers that already had stored earnings dates (#300)
    failed: list[str] = field(default_factory=list)


_NO_EARNINGS_MARKERS = ("no earnings dates", "delisted", "earnings date")


def is_no_earnings_data(exc: BaseException) -> bool:
    """True when yfinance says the symbol has no earnings dates (#297), not a network/parse error.

    yfinance logs "No earnings dates found, symbol may be delisted" and returns None, which the
    fetcher turns into an empty list; some code paths raise it instead as ``YFEarningsDateMissing``
    or a ``KeyError`` carrying that text. yfinance 1.8.0 raises ``KeyError(['Earnings Date'])``
    for a ticker whose earnings table is missing (#300). Any other error stays a failure; a real
    format change is caught by the CLI's nothing-synced guard instead.
    """
    if type(exc).__name__ == "YFEarningsDateMissing":
        return True
    if isinstance(exc, KeyError) or type(exc).__name__ == "YFTickerMissingError":
        text = " ".join(str(a) for a in exc.args).lower()
        return any(m in text for m in _NO_EARNINGS_MARKERS)
    return False


def _http_get(url: str) -> str:
    from curl_cffi import requests

    resp = requests.get(url, timeout=30, headers={"User-Agent": "StockHub calendar sync"})
    resp.raise_for_status()
    return str(resp.text)


def sync_central_banks(
    db: Session,
    *,
    kinds: Sequence[str] = CENTRAL_BANK_KINDS,
    fetch_html: Callable[[str], str] | None = None,
    now: datetime | None = None,
) -> SyncResult:
    """Fetch FOMC and BoJ meeting dates from the official pages; load BI's published list."""
    fetch = fetch_html or _http_get
    now = now or datetime.now(timezone.utc)
    result = SyncResult()
    plan: dict[str, tuple[str, str, Callable[[], list[sources.Meeting]]]] = {
        "fomc": ("fed", sources.FOMC_URL, lambda: sources.parse_fomc(fetch(sources.FOMC_URL))),
        "boj": ("boj", sources.BOJ_URL, lambda: sources.parse_boj(fetch(sources.BOJ_URL))),
        "bi_rdg": ("bi", sources.BI_URL, sources.bi_rdg_meetings),
    }
    for kind in kinds:
        source, url, load = plan[kind]
        try:
            meetings = load()
            if not meetings:
                raise ValueError("no meeting dates found (page layout changed?)")
            added, sup = store_events(
                db,
                kind=kind,
                ticker_id=None,
                items=[(s, e, "scheduled") for s, e in meetings],
                source=source,
                source_url=url,
                now=now,
            )
            db.commit()
            result.added += added
            result.superseded += sup
            result.synced += 1
        except Exception as exc:  # one source down must not stop the others
            db.rollback()
            log.warning("calendar %s failed: %s", kind, exc)
            result.failed.append(f"{kind}: {type(exc).__name__}: {exc}")
    return result


FetchEarnings = Callable[[str, str, str], list[tuple[date, str]]]


def sync_earnings(
    db: Session,
    tickers: Sequence[Ticker],
    *,
    fetch: FetchEarnings | None = None,
    max_age_days: int = 7,
    now: datetime | None = None,
) -> SyncResult:
    """Fetch Yahoo earnings dates per ticker; tickers seen within ``max_age_days`` are skipped."""
    from app.services.data_sync import DataSyncService
    from app.tools.yfinance import fetch_earnings_dates

    fetch = fetch or fetch_earnings_dates
    now = now or datetime.now(timezone.utc)
    target = DataSyncService(db)
    result = SyncResult()
    fresh_after = now - timedelta(days=max_age_days)
    last_seen = dict(
        db.execute(
            select(CalendarEvent.ticker_id, func.max(CalendarEvent.last_seen_at))
            .where(CalendarEvent.kind == "earnings")
            .group_by(CalendarEvent.ticker_id)
        ).all()
    )
    for ticker in tickers:
        seen = last_seen.get(ticker.id)
        if max_age_days > 0 and seen is not None and seen >= fresh_after:
            result.skipped += 1
            continue
        if seen is not None:
            result.refetched_known += 1
        symbol, suffix = target.fetch_target(ticker)
        try:
            rows = fetch(symbol, suffix, ticker.timezone or "UTC")
        except Exception as exc:  # one bad symbol must not stop the run
            db.rollback()
            if is_no_earnings_data(exc):
                result.no_data += 1
            else:
                result.failed.append(f"{ticker.symbol}: {type(exc).__name__}: {str(exc)[:160]}")
            continue
        if not rows:
            result.no_data += 1
            continue
        try:
            added, sup = store_events(
                db,
                kind="earnings",
                ticker_id=ticker.id,
                items=[(None, d, status) for d, status in rows],
                source="yahoo",
                source_url=None,
                now=now,
            )
            db.commit()
            result.added += added
            result.superseded += sup
            result.synced += 1
        except Exception as exc:  # a store error on one symbol must not stop the run
            db.rollback()
            result.failed.append(f"{ticker.symbol}: {type(exc).__name__}: {str(exc)[:160]}")
    return result


def list_events(
    db: Session,
    *,
    ticker_id: int | None,
    start: date | None,
    end: date | None,
    kinds: Sequence[str],
    as_of: datetime | None,
    limit: int,
) -> tuple[int, list[tuple[CalendarEvent, str | None]]]:
    """Events in a date window, oldest first, with the ticker symbol of earnings rows.

    With ``ticker_id`` the ticker's own earnings plus the central-bank events; without it only
    the central-bank events. ``as_of`` replays the calendar as known at that instant.
    """
    where: list[ColumnElement[bool]] = [CalendarEvent.kind.in_(list(kinds))]
    scope: list[ColumnElement[bool]] = [CalendarEvent.ticker_id.is_(None)]
    if ticker_id is not None:
        scope.append(CalendarEvent.ticker_id == ticker_id)
    where.append(or_(*scope))
    if start:
        where.append(CalendarEvent.event_date >= start)
    if end:
        where.append(CalendarEvent.event_date <= end)
    if as_of is None:
        where.append(CalendarEvent.superseded_at.is_(None))
    else:
        where.append(CalendarEvent.first_seen_at <= as_of)
        where.append(
            or_(CalendarEvent.superseded_at.is_(None), CalendarEvent.superseded_at > as_of)
        )
    total = db.scalar(select(func.count()).select_from(CalendarEvent).where(*where)) or 0
    rows = db.execute(
        select(CalendarEvent, Ticker.symbol)
        .outerjoin(Ticker, Ticker.id == CalendarEvent.ticker_id)
        .where(*where)
        .order_by(CalendarEvent.event_date, CalendarEvent.kind, CalendarEvent.id)
        .limit(limit)
    ).all()
    return int(total), [(ev, sym) for ev, sym in rows]
