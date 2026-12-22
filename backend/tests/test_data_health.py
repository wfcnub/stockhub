"""Data-health monitor (#193): checks, revision capture, endpoint and CLI."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.database import get_db
from app.health import __main__ as cli
from app.health.checks import (
    SUSPENDED_BARS,
    find_spikes,
    missed_trading_days,
    prune_revisions,
    run_data_checks,
)
from app.main import app
from app.models import DailyPrice, Index, PriceRevision, SyncJob, Ticker
from app.services.data_sync import DataSyncService

URL = "/api/v1/health/data"
# Thu 2026-12-10 19:30 WIB: after the IDX cutoff (17:00) plus the 1h grace.
NOW = datetime(2026, 12, 10, 12, 30, tzinfo=timezone.utc)
UTC = timezone.utc


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _bar(ticker: Ticker, d: date, close: float = 100.0, **over) -> DailyPrice:
    values = {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1000}
    values.update(over)
    return DailyPrice(ticker_id=ticker.id, date=d, adj_close=values["close"], **values)


# Weekdays 1-10 Dec 2026, with Tue 8 Dec as a market holiday nobody traded.
SESSIONS = [date(2026, 12, d) for d in (1, 2, 3, 4, 7, 9, 10)]


@pytest.fixture()
def seeded(db_session: Session) -> dict[str, Ticker]:
    jci = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    lq = Index(code="LQ45", name="LQ45", yfinance_suffix=".JK")
    db_session.add_all([jci, lq])
    db_session.flush()
    t = {
        s: Ticker(symbol=s, name=s, index_id=jci.id)
        for s in ("AAAA", "BBBB", "CCCC", "DDDD", "STAL", "GAPS", "ZERO")
    }
    t["LQAA"] = Ticker(symbol="LQAA", name="LQAA", index_id=lq.id)
    db_session.add_all(t.values())
    db_session.flush()
    for sym, ticker in t.items():
        for d in SESSIONS:
            if sym == "STAL" and d >= date(2026, 12, 9):
                continue  # no bar on the last two sessions
            if sym == "GAPS" and d == date(2026, 12, 3):
                continue  # a hole in the middle
            if sym == "ZERO" and d == date(2026, 12, 4):
                db_session.add(_bar(ticker, d, low=0.0))
                continue
            db_session.add(_bar(ticker, d))
    db_session.add_all(
        [
            SyncJob(
                sync_id="s-jci",
                index_id=jci.id,
                status="completed",
                completed_at=datetime(2026, 12, 9, 10, 37, tzinfo=UTC),
            ),
            SyncJob(
                sync_id="s-lq",
                index_id=lq.id,
                status="completed",
                completed_at=datetime(2026, 12, 10, 10, 45, tzinfo=UTC),
            ),
            SyncJob(
                sync_id="s-fail",
                index_id=jci.id,
                status="failed",
                completed_at=datetime(2026, 12, 10, 11, 0, tzinfo=UTC),
            ),
        ]
    )
    db_session.flush()
    return t


def _checks(body: dict) -> dict[str, dict]:
    return {c["id"]: c for c in body["checks"]}


def test_checks_find_each_problem_and_skip_holidays(
    db_session: Session, seeded: dict[str, Ticker]
) -> None:
    jci = db_session.scalar(select(Index).where(Index.code == "JCI"))
    result = run_data_checks(db_session, jci, NOW)
    checks = _checks(result)
    assert list(checks) == [
        "stale_bars",
        "missing_sessions",
        "zero_null_ohlc",
        "history_rewrites",
        "price_spikes",
        "sync_missed",
        "late_macro_series",
        "obsolete_corrections",
        "dividend_rewrites",
    ]
    assert checks["stale_bars"]["sample_tickers"] == ["STAL"]
    assert checks["stale_bars"]["status"] == "warn"
    # GAPS misses 3 Dec; the 8 Dec holiday (no bars anywhere) is not a gap for anyone.
    assert checks["missing_sessions"]["sample_tickers"] == ["GAPS"]
    assert checks["zero_null_ohlc"]["sample_tickers"] == ["ZERO"]
    assert checks["history_rewrites"]["count"] == 0
    assert checks["history_rewrites"]["status"] == "ok"
    assert checks["price_spikes"]["count"] == 0
    assert checks["price_spikes"]["status"] == "ok"
    # JCI last synced Wed 9 Dec 17:37 WIB; Thu 10 Dec is missed (the #226 case).
    assert checks["sync_missed"]["count"] == 1
    assert checks["sync_missed"]["status"] == "warn"
    assert checks["sync_missed"]["sample_tickers"] == ["JCI"]
    assert "JCI 1" in checks["sync_missed"]["detail"]
    assert result["status"] == "warn"
    assert result["index"] == "JCI"
    assert result["last_run_at"] == datetime(2026, 12, 10, 11, 0, tzinfo=UTC)


def test_stale_bars_skips_suspended_like_tickers(
    db_session: Session, seeded: dict[str, Ticker]
) -> None:
    """Zero volume on the last SUSPENDED_BARS bars and behind: named in detail, not counted.

    The source posts the flat filler bars of suspended IDX names a day late (87 on prod on
    2026-12-10, 74 of them flat and zero-volume for 20 sessions).
    """
    jci = db_session.scalar(select(Index).where(Index.code == "JCI"))
    assert jci is not None
    days = [date(2026, 10, 26) + timedelta(days=i) for i in range(36)]
    days = [d for d in days if d.weekday() < 5 and d < date(2026, 12, 1)][-SUSPENDED_BARS:]
    assert len(days) == SUSPENDED_BARS
    susp = Ticker(symbol="SUSP", name="SUSP", index_id=jci.id)
    thin = Ticker(symbol="THIN", name="THIN", index_id=jci.id)
    db_session.add_all([susp, thin])
    db_session.flush()
    for d in [*days, *SESSIONS[:-1]]:
        db_session.add(_bar(susp, d, volume=0))
        db_session.add(_bar(thin, d, volume=100 if d == SESSIONS[-2] else 0))
    db_session.flush()

    stale = _checks(run_data_checks(db_session, jci, NOW))["stale_bars"]
    assert stale["sample_tickers"] == ["STAL", "THIN"]
    assert stale["count"] == 2
    assert "1 behind but suspended-like" in stale["detail"]
    assert "SUSP" in stale["detail"]


def test_failing_thresholds_make_the_status_fail(
    db_session: Session, seeded: dict[str, Ticker]
) -> None:
    jci = db_session.scalar(select(Index).where(Index.code == "JCI"))
    later = datetime(2026, 12, 11, 12, 30, tzinfo=UTC)  # Friday evening WIB: 2 days missed
    checks = _checks(run_data_checks(db_session, jci, later))
    assert checks["sync_missed"]["count"] == 2
    assert checks["sync_missed"]["status"] == "fail"


def test_all_indexes_scope(db_session: Session, seeded: dict[str, Ticker]) -> None:
    result = run_data_checks(db_session, None, NOW)
    assert result["index"] is None
    checks = _checks(result)
    # LQ45 synced on Thursday after the cutoff; only JCI is late.
    assert checks["sync_missed"]["sample_tickers"] == ["JCI"]
    assert checks["stale_bars"]["sample_tickers"] == ["STAL"]


def _idx(**over) -> Index:
    values = {"code": "JCI", "exchange": "IDX", "asset_class": "equity", "timezone": "Asia/Jakarta"}
    values.update(over)
    return Index(**values)


@pytest.mark.parametrize(
    ("last_ok", "now", "expected"),
    [
        # #226: synced Wed 17:37 WIB, now Thu 19:30 WIB -> Thursday missed.
        (datetime(2026, 12, 9, 10, 37, tzinfo=UTC), NOW, 1),
        # Thu 17:30 WIB: the cutoff passed but the 1h grace has not.
        (datetime(2026, 12, 9, 10, 37, tzinfo=UTC), datetime(2026, 12, 10, 10, 30, tzinfo=UTC), 0),
        # A sync before Thursday's cutoff does not cover Thursday.
        (datetime(2026, 12, 10, 9, 0, tzinfo=UTC), NOW, 1),
        (datetime(2026, 12, 10, 10, 5, tzinfo=UTC), NOW, 0),
        # Synced Fri evening, checked Mon morning: the weekend is not missed.
        (datetime(2026, 12, 4, 11, 0, tzinfo=UTC), datetime(2026, 12, 7, 2, 0, tzinfo=UTC), 0),
        # Synced Fri evening, checked Tue evening: Mon and Tue missed.
        (datetime(2026, 12, 4, 11, 0, tzinfo=UTC), datetime(2026, 12, 8, 12, 0, tzinfo=UTC), 2),
        (None, NOW, None),
    ],
)
def test_missed_trading_days(last_ok, now, expected) -> None:
    assert missed_trading_days(_idx(), last_ok, now) == expected


def test_missed_trading_days_holidays_and_markets(monkeypatch: pytest.MonkeyPatch) -> None:
    last = datetime(2026, 12, 9, 10, 37, tzinfo=UTC)
    monkeypatch.setattr(settings, "MARKET_HOLIDAYS", {"IDX": [date(2026, 12, 10)]})
    assert missed_trading_days(_idx(), last, NOW) == 0
    # US: Thu 10 Dec 16:30 ET + 1h = 22:30 UTC.
    us = _idx(code="SP500", exchange="US", timezone="America/New_York")
    us_last = datetime(2026, 12, 9, 22, 0, tzinfo=UTC)
    assert missed_trading_days(us, us_last, datetime(2026, 12, 10, 22, 0, tzinfo=UTC)) == 0
    assert missed_trading_days(us, us_last, datetime(2026, 12, 10, 23, 0, tzinfo=UTC)) == 1
    # Crypto trades every day: Saturday's bar is final at Sunday 00:00 UTC.
    crypto = _idx(code="CRYPTO", exchange="US", asset_class="crypto", timezone="UTC")
    sat = datetime(2026, 12, 12, 0, 30, tzinfo=UTC)
    assert missed_trading_days(crypto, sat, datetime(2026, 12, 13, 2, 0, tzinfo=UTC)) == 1


def test_sync_records_close_revisions(db_session: Session, seeded: dict[str, Ticker]) -> None:
    ticker = seeded["AAAA"]
    svc = DataSyncService(db_session, sync_id="s-rev")
    frame = pd.DataFrame(
        [
            # 1 Dec: rewritten by 5%; 2 Dec: by 0.5% (below the 1% default); 3 Dec: unchanged.
            {"Date": date(2026, 12, 1), "Open": 105, "High": 106, "Low": 104, "Close": 105.0},
            {"Date": date(2026, 12, 2), "Open": 100, "High": 101, "Low": 99, "Close": 100.5},
            {"Date": date(2026, 12, 3), "Open": 100, "High": 101, "Low": 99, "Close": 100.0},
            # A new bar is not a revision.
            {"Date": date(2026, 12, 11), "Open": 100, "High": 101, "Low": 99, "Close": 100.0},
        ]
    ).assign(Volume=1000)
    svc._upsert_prices(ticker.id, frame)
    rows = db_session.scalars(select(PriceRevision).order_by(PriceRevision.date)).all()
    assert [(r.date, r.old_close, r.new_close, r.sync_id) for r in rows] == [
        (date(2026, 12, 1), 100.0, 105.0, "s-rev"),
        (date(2026, 12, 2), 100.0, 100.5, "s-rev"),
    ]
    # A re-run with the same data logs nothing new.
    svc._upsert_prices(ticker.id, frame)
    assert db_session.scalar(select(func.count()).select_from(PriceRevision)) == 2

    jci = db_session.scalar(select(Index).where(Index.code == "JCI"))
    now = datetime.now(UTC)
    rewrites = _checks(run_data_checks(db_session, jci, now))["history_rewrites"]
    assert rewrites["sample_tickers"] == ["AAAA"]
    assert "5.0%" in rewrites["detail"]

    for r in rows:
        r.detected_at = now - timedelta(days=settings.DATA_HEALTH_RETENTION_DAYS + 1)
    db_session.flush()
    assert prune_revisions(db_session, now) == 2
    assert db_session.scalar(select(func.count()).select_from(PriceRevision)) == 0


def test_endpoint(client: TestClient, seeded: dict[str, Ticker]) -> None:
    body = client.get(URL, params={"index": "jci"}).json()
    assert body["index"] == "JCI"
    assert body["status"] in {"warn", "fail"}
    first = body["checks"][0]
    assert set(first) == {"id", "status", "count", "threshold", "sample_tickers", "detail", "jobs"}
    assert first["threshold"] == {"warn": 1, "fail": 20}
    assert client.get(URL, params={"index": "NOPE"}).status_code == 404
    assert client.get(URL).json()["index"] is None


def test_endpoint_empty_database(client: TestClient) -> None:
    body = client.get(URL).json()
    assert body["status"] == "ok"
    assert body["last_run_at"] is None
    assert [c["count"] for c in body["checks"]] == [0, 0, 0, 0, 0, 0, 0, 0, 0]


def test_cli(
    db_session: Session,
    seeded: dict[str, Ticker],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_session.commit()
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=db_session.get_bind()))
    assert cli.main(["latest", "--index", "JCI", "--format", "kv"]) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith("status=")
    assert "index=JCI" in line and "stale_bars=warn:1" in line
    assert "pruned_revisions" not in line
    assert cli.main(["check", "--format", "kv", "--strict"]) in (1, 2)
    assert "pruned_revisions=0 cleared_rewrite_snapshots=0" in capsys.readouterr().out
    assert cli.main(["latest", "--index", "NOPE"]) == cli.EXIT_UNKNOWN_INDEX


# --- price_spikes (#247) ---------------------------------------------------------------------


def _series(*closes: float) -> list[tuple[date, float]]:
    return [(date(2023, 5, 15) + timedelta(days=i), c) for i, c in enumerate(closes)]


def test_spike_finds_the_tmas_placeholder_bar() -> None:
    # #249: 2023-05-22 265.5, 2023-05-23 38.6 (zero-volume placeholder), 2023-05-24 254.8.
    got = find_spikes(_series(270.0, 265.5, 38.6, 254.8, 250.0))
    assert [(d, round(m, 1)) for d, m in got] == [(date(2023, 5, 17), -85.5)]


def test_spike_up_that_reverses_is_found() -> None:
    assert [d for d, _ in find_spikes(_series(100.0, 100.0, 160.0, 101.0))] == [date(2023, 5, 17)]


@pytest.mark.parametrize(
    "closes",
    [
        (265.5, 26.6, 27.0, 26.8),  # unadjusted 1:10 split: no reversal (actions check's job)
        (100.0, 135.0, 100.0),  # IDX auto-rejection size move: under 40%
        (100.0, 160.0, 150.0, 155.0),  # big move, small give-back (< half): a real gap
        (100.0, 100.0, 15.0),  # newest bar: no next bar yet, judged on the next run
    ],
)
def test_spike_ignores_real_moves(closes: tuple[float, ...]) -> None:
    assert find_spikes(_series(*closes)) == []


def test_price_spikes_check_and_endpoint(
    db_session: Session, seeded: dict[str, Ticker], client: TestClient
) -> None:
    bar = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == seeded["AAAA"].id, DailyPrice.date == date(2026, 12, 3)
        )
    )
    assert bar is not None
    bar.close = 10.0  # 100 -> 10 -> 100 around 3 Dec
    db_session.flush()
    jci = db_session.scalar(select(Index).where(Index.code == "JCI"))
    spikes = _checks(run_data_checks(db_session, jci, NOW))["price_spikes"]
    assert spikes["count"] == 1
    assert spikes["status"] == "warn"
    assert spikes["sample_tickers"] == ["AAAA"]
    assert "AAAA 2026-12-03 -90.0%" in spikes["detail"]

    body = client.get(URL, params={"index": "jci"}).json()
    assert "price_spikes" in {c["id"] for c in body["checks"]}
