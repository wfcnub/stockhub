"""Calendar events (#282): source parsers, the no-look-ahead store and the read endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.calendar_events import sources
from app.calendar_events.__main__ import build_parser
from app.calendar_events.service import store_events, sync_central_banks, sync_earnings
from app.db.database import get_db
from app.main import app
from app.models import CalendarEvent, Index, Ticker
from app.tools.yfinance import parse_earnings_dates

NOW = datetime(2026, 12, 11, 3, 0, tzinfo=timezone.utc)

FOMC_HTML = """
<h4><a id="1">2026 FOMC Meetings</a></h4>
<div class="row fomc-meeting"><div class="fomc-meeting__month col"><strong>January</strong></div>
<div class="fomc-meeting__date col">27-28</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col"><strong>March</strong></div>
<div class="fomc-meeting__date col">17-18*</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col"><strong>Oct/Nov</strong></div>
<div class="fomc-meeting__date col">31-1</div></div>
<h4><a id="2">2025 FOMC Meetings</a></h4>
<div class="row fomc-meeting"><div class="fomc-meeting__month col"><strong>December</strong></div>
<div class="fomc-meeting__date col">9-10*</div></div>
<div class="row fomc-meeting"><div class="fomc-meeting__month col"><strong>October</strong></div>
<div class="fomc-meeting__date col">11 (notation vote)</div></div>
"""

BOJ_HTML = """
<h2 id="p2026">2026</h2><table><thead><tr><th>Date of MPM</th></tr></thead><tbody>
<tr><td><a href="/a.pdf">Jan. 22 (Thurs.), 23 (Fri.) [PDF 171KB]</a></td>
<td><a>Feb. 2 (Mon.) [PDF]</a></td></tr>
<tr><td><a href="/b.pdf">Mar. 31 (Tues.), Apr. 1 (Wed.) [PDF 134KB]</a></td><td>-</td></tr>
<tr><td><a href="/c.pdf">Sept. 17 (Thurs.), 18 (Fri.) [PDF 1KB]</a></td><td>-</td></tr>
</tbody></table>
<h2 id="p2027">2027</h2><table><tbody>
<tr><td><a href="/d.pdf">Jan. 21 (Thurs.), 22 (Fri.)</a></td></tr>
</tbody></table>
"""


def test_parse_fomc_takes_the_decision_day_and_skips_notation_votes() -> None:
    assert sources.parse_fomc(FOMC_HTML) == [
        (date(2025, 12, 9), date(2025, 12, 10)),
        (date(2026, 1, 27), date(2026, 1, 28)),
        (date(2026, 3, 17), date(2026, 3, 18)),
        (date(2026, 10, 31), date(2026, 11, 1)),
    ]


def test_parse_boj_uses_the_first_column_only() -> None:
    assert sources.parse_boj(BOJ_HTML) == [
        (date(2026, 1, 22), date(2026, 1, 23)),
        (date(2026, 3, 31), date(2026, 4, 1)),
        (date(2026, 9, 17), date(2026, 9, 18)),
        (date(2027, 1, 21), date(2027, 1, 22)),
    ]


def test_bi_list_has_twelve_two_day_meetings_in_2026() -> None:
    meetings = [m for m in sources.bi_rdg_meetings() if m[0].year == 2026]
    assert len(meetings) == 12
    assert all((end - start).days == 1 for start, end in meetings)


def test_parse_earnings_dates_uses_the_exchange_date_and_reported_flag() -> None:
    idx = pd.DatetimeIndex(
        [
            pd.Timestamp("2026-10-26 20:00", tz="America/New_York"),  # 08:00 next day in Jakarta
            pd.Timestamp("2027-01-26 04:00", tz="America/New_York"),
        ]
    )
    frame = pd.DataFrame({"Reported EPS": [128.0, float("nan")]}, index=idx)
    assert parse_earnings_dates(frame, "Asia/Jakarta") == [
        (date(2026, 10, 27), "reported"),
        (date(2027, 1, 26), "scheduled"),
    ]
    assert parse_earnings_dates(None) == []


def test_cli_parser_defaults() -> None:
    args = build_parser().parse_args(["sync"])
    assert (args.kinds, args.max_age_days) == ("earnings,fomc,boj,bi_rdg", 7)


@pytest.fixture()
def db(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db: Session) -> Iterator[TestClient]:
    def _override():
        yield db

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _ticker(db: Session, symbol: str = "BBCA") -> Ticker:
    idx = Index(code="JCI", name="Jakarta", yfinance_suffix=".JK")
    db.add(idx)
    db.flush()
    t = Ticker(symbol=symbol, index_id=idx.id, timezone="Asia/Jakarta")
    db.add(t)
    db.flush()
    return t


def _store(db: Session, t: Ticker, dates: list[tuple[date, str]], now: datetime) -> tuple[int, int]:
    out = store_events(
        db,
        kind="earnings",
        ticker_id=t.id,
        items=[(None, d, s) for d, s in dates],
        source="yahoo",
        source_url=None,
        now=now,
    )
    db.commit()
    return out


def test_a_moved_future_date_is_superseded_not_edited(db: Session) -> None:
    t = _ticker(db)
    past, future = date(2026, 10, 27), date(2027, 1, 26)
    assert _store(db, t, [(past, "reported"), (future, "scheduled")], NOW) == (2, 0)
    later = NOW + timedelta(days=3)
    assert _store(db, t, [(past, "reported"), (date(2027, 2, 2), "scheduled")], later) == (1, 1)
    rows = {r.event_date: r for r in db.scalars(select(CalendarEvent))}
    assert rows[future].superseded_at == later and rows[future].first_seen_at == NOW
    assert rows[date(2027, 2, 2)].first_seen_at == later
    assert rows[past].superseded_at is None  # a past, reported date is never retired
    # an empty fetch changes nothing
    assert _store(db, t, [], later + timedelta(days=1)) == (0, 0)
    assert (
        db.scalar(
            select(CalendarEvent.superseded_at).where(CalendarEvent.event_date == date(2027, 2, 2))
        )
        is None
    )


def test_endpoint_defaults_as_of_and_filters(client: TestClient, db: Session) -> None:
    t = _ticker(db)
    _store(db, t, [(date(2027, 1, 26), "scheduled")], NOW)
    _store(db, t, [(date(2027, 2, 2), "scheduled")], NOW + timedelta(days=3))
    sync_central_banks(
        db,
        kinds=["bi_rdg"],
        now=NOW,
    )

    r = client.get("/api/v1/calendar/events", params={"symbol": "BBCA", "kinds": "earnings"})
    assert r.status_code == 200, r.text
    assert [e["event_date"] for e in r.json()["data"]] == ["2027-02-02"]
    assert r.json()["data"][0]["symbol"] == "BBCA"

    # as known three days ago the old date was the calendar
    asof = (NOW + timedelta(days=1)).isoformat()
    old = client.get(
        "/api/v1/calendar/events", params={"symbol": "BBCA", "kinds": "earnings", "as_of": asof}
    ).json()
    assert [e["event_date"] for e in old["data"]] == ["2027-01-26"]
    # before the first sync nothing was known
    none = client.get(
        "/api/v1/calendar/events",
        params={"symbol": "BBCA", "as_of": (NOW - timedelta(days=1)).isoformat()},
    ).json()
    assert none["total"] == 0

    # no symbol: central banks only; window and kinds filter
    bank = client.get(
        "/api/v1/calendar/events", params={"from": "2026-12-01", "to": "2026-12-31"}
    ).json()
    assert [(e["kind"], e["event_date"], e["starts_on"]) for e in bank["data"]] == [
        ("bi_rdg", "2026-12-16", "2026-12-15")
    ]
    assert client.get("/api/v1/calendar/events", params={"kinds": "fomc"}).json()["total"] == 0


@pytest.mark.parametrize(
    ("params", "code"),
    [
        ({"kinds": "nope"}, 400),
        ({"from": "2026-12-31", "to": "2026-12-01"}, 400),
        ({"symbol": "NOSUCH"}, 404),
    ],
)
def test_endpoint_errors(
    client: TestClient, db: Session, params: dict[str, str], code: int
) -> None:
    _ticker(db)
    db.commit()
    assert client.get("/api/v1/calendar/events", params=params).status_code == code


def test_central_bank_sync_survives_one_source_failing(db: Session) -> None:
    def fetch(url: str) -> str:
        if url == sources.BOJ_URL:
            raise RuntimeError("down")
        return FOMC_HTML

    res = sync_central_banks(db, fetch_html=fetch, now=NOW)
    assert res.synced == 2 and len(res.failed) == 1 and res.failed[0].startswith("boj")
    kinds = {k for (k,) in db.execute(select(CalendarEvent.kind).distinct())}
    assert kinds == {"fomc", "bi_rdg"}


def test_earnings_sync_skips_fresh_tickers_and_isolates_failures(db: Session) -> None:
    good = _ticker(db, "BBCA")
    bad = Ticker(symbol="BBRI", index_id=good.index_id, timezone="Asia/Jakarta")
    db.add(bad)
    db.flush()
    calls: list[str] = []

    def fetch(symbol: str, suffix: str, tz: str) -> list[tuple[date, str]]:
        calls.append(symbol)
        if symbol == "BBRI":
            raise RuntimeError("boom")
        return [(date(2027, 1, 26), "scheduled")]

    res = sync_earnings(db, [good, bad], fetch=fetch, now=NOW)
    assert (res.synced, res.added, len(res.failed)) == (1, 1, 1)
    again = sync_earnings(db, [good, bad], fetch=fetch, now=NOW + timedelta(days=2))
    assert again.skipped == 1 and calls == ["BBCA", "BBRI", "BBRI"]
    refresh = sync_earnings(db, [good], fetch=fetch, now=NOW + timedelta(days=9))
    assert refresh.synced == 1 and refresh.added == 0
