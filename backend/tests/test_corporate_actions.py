"""Corporate actions (#192): parsing, storage, split-scale check and the actions endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.actions.__main__ import main as cli_main
from app.actions.service import (
    CONSISTENT,
    STEP_LOOKBACK_BARS,
    UNADJUSTED,
    UNKNOWN,
    classify_split,
    find_split_step,
    select_tickers,
    split_checks,
    store_actions,
    sync_actions,
)
from app.db.database import get_db
from app.main import app
from app.models import CorporateAction, DailyPrice, Index, Ticker
from app.tools.yfinance import parse_actions

SPLIT_DAY = date(2021, 10, 13)  # BBCA 1:5 split (Yahoo: Stock Splits 5.0)


@pytest.fixture
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _ticker(db: Session, symbol: str, closes: dict[date, float]) -> Ticker:
    index = db.scalar(select(Index).where(Index.code == "JCI"))
    if index is None:
        index = Index(code="JCI", name="Jakarta", yfinance_suffix=".JK")
        db.add(index)
        db.flush()
    t = Ticker(symbol=symbol, index_id=index.id)
    db.add(t)
    db.flush()
    for d, c in closes.items():
        db.add(DailyPrice(ticker_id=t.id, date=d, open=c, high=c, low=c, close=c, volume=1))
    db.flush()
    return t


def _around_split(before: float, after: float) -> dict[date, float]:
    return {
        SPLIT_DAY - timedelta(days=2): before,
        SPLIT_DAY - timedelta(days=1): before,
        SPLIT_DAY: after,
        SPLIT_DAY + timedelta(days=1): after,
    }


# ----------------------------------------------------------------------------- pure


def test_parse_actions_keeps_positive_dividends_and_real_splits():
    idx = pd.to_datetime(["2008-01-28", "2021-10-13", "2026-06-17", "2026-07-01"]).tz_localize(
        "Asia/Jakarta"
    )
    frame = pd.DataFrame(
        {"Dividends": [0.0, 0.0, 20.0, float("nan")], "Stock Splits": [2.0, 5.0, 0.0, 1.0]},
        index=idx,
    )
    assert parse_actions(frame) == [
        (date(2008, 1, 28), "split", 2.0),
        (SPLIT_DAY, "split", 5.0),
        (date(2026, 6, 17), "dividend", 20.0),
    ]
    # Yahoo leaves out "Stock Splits" for symbols that never split (e.g. BREN.JK)
    only_div = pd.DataFrame({"Dividends": [1.5]}, index=idx[:1])
    assert parse_actions(only_div) == [(date(2008, 1, 28), "dividend", 1.5)]
    assert parse_actions(pd.DataFrame()) == [] and parse_actions(None) == []


@pytest.mark.parametrize(
    ("prev", "close", "ratio", "expected"),
    [
        (36600.0, 7525.0, 5.0, UNADJUSTED),  # BBCA stored before the 1:5 split, then after it
        (7320.0, 7525.0, 5.0, CONSISTENT),  # Yahoo today: 7320 -> 7525 across 2021-10-13
        (1790.0, 1520.0, 5.0, CONSISTENT),  # a -15% limit-down day is still not a split
        (100.0, 1000.0, 0.1, UNADJUSTED),  # 10:1 reverse split, unadjusted
        (100.0, 98.0, 1.1, UNKNOWN),  # a 10% bonus issue cannot be told from a normal move
        (None, 100.0, 5.0, UNKNOWN),
    ],
)
def test_classify_split(prev, close, ratio, expected):
    assert classify_split(prev, close, ratio) == expected


@pytest.mark.parametrize(
    ("closes", "ratio", "step"),
    [
        ([3330.0, 3120.0, 640.0, 632.0], 5.0, 2),  # PRDA 2026-12-10: 4.9x
        ([100.0, 102.0, 1010.0], 0.1, 2),  # 10:1 reverse split
        ([1000.0, 850.0, 840.0], 5.0, None),  # limit down before a 1:5 split
        ([1000.0, 850.0, 722.0], 1.5, None),  # two limit-down days before a 3:2 split
        ([1000.0, 500.0, 495.0], 5.0, None),  # a halved price is not a 1:5 step
        ([1000.0, 750.0, 740.0], 1.25, None),  # ratio too small to search for
        ([0.0, 500.0, 100.0, 21.0], 5.0, 2),  # the jump nearest to the ratio wins
        ([826.6, 826.6, 562.1, 784.5], 1.5, None),  # BPFI 2022-01-31: one odd bar that recovers
        ([], 5.0, None),
    ],
)
def test_find_split_step(closes, ratio, step):
    assert find_split_step(closes, ratio) == step


# ----------------------------------------------------------------------------- DB


def test_store_actions_is_idempotent_and_updates_a_changed_value(db_session: Session):
    t = _ticker(db_session, "BBCA", {})
    rows = [(SPLIT_DAY, "split", 5.0), (date(2026, 6, 17), "dividend", 20.0)]
    assert store_actions(db_session, t.id, rows) == 2
    assert store_actions(db_session, t.id, rows) == 0
    assert store_actions(db_session, t.id, [(date(2026, 6, 17), "dividend", 21.0)]) == 0
    stored = {
        (a.ex_date, a.action_type): a.value
        for a in db_session.scalars(select(CorporateAction)).all()
    }
    assert stored == {(SPLIT_DAY, "split"): 5.0, (date(2026, 6, 17), "dividend"): 21.0}


def test_split_checks_flag_unadjusted_history_only(db_session: Session):
    raw = _ticker(db_session, "BBCA", _around_split(36600.0, 7525.0))
    adjusted = _ticker(db_session, "BBRI", _around_split(7320.0, 7525.0))
    outside = _ticker(db_session, "TLKM", {date(2024, 1, 2): 4000.0})
    for t in (raw, adjusted, outside):
        store_actions(db_session, t.id, [(SPLIT_DAY, "split", 5.0)])
    checks = {c.symbol: c for c in split_checks(db_session, [raw, adjusted, outside])}
    assert checks["BBCA"].status == UNADJUSTED and checks["BBCA"].prev_close == 36600.0
    assert checks["BBRI"].status == CONSISTENT
    assert "TLKM" not in checks  # the split predates its stored history


def test_split_checks_skip_zero_volume_placeholder_bars(db_session: Session):
    """TMAS 2023-05-23 (#249): one flat zero-volume bar at ~1/7 of the price on the ex-date,
    while the traded history around it is on one scale."""
    t = _ticker(
        db_session,
        "TMAS",
        {
            SPLIT_DAY - timedelta(days=1): 265.54,
            SPLIT_DAY + timedelta(days=1): 254.85,
            SPLIT_DAY + timedelta(days=2): 263.76,
        },
    )
    db_session.add(
        DailyPrice(
            ticker_id=t.id, date=SPLIT_DAY, open=38.58, high=38.58, low=38.58, close=38.58, volume=0
        )
    )
    # A zero-volume bar before the ex-date is skipped too; a bar without volume counts.
    db_session.add(
        DailyPrice(
            ticker_id=t.id,
            date=SPLIT_DAY - timedelta(days=3),
            open=1.0,
            high=1.0,
            low=1.0,
            close=1.0,
            volume=0,
        )
    )
    store_actions(db_session, t.id, [(SPLIT_DAY, "split", 10.0)])
    (check,) = split_checks(db_session, [t])
    assert (check.prev_close, check.close, check.status) == (265.54, 254.85, CONSISTENT)
    assert check.step_date is None

    db_session.execute(
        DailyPrice.__table__.update()
        .where(DailyPrice.ticker_id == t.id, DailyPrice.date == SPLIT_DAY - timedelta(days=1))
        .values(volume=None)
    )
    (check,) = split_checks(db_session, [t])
    assert check.prev_close == 265.54


PRDA_EX = date(2026, 12, 18)
PRDA_CLOSES = {
    date(2026, 12, 7): 3320.0,
    date(2026, 12, 8): 3330.0,
    date(2026, 12, 9): 3120.0,
    date(2026, 12, 10): 640.0,
    date(2026, 12, 11): 632.0,
    date(2026, 12, 14): 632.0,
    date(2026, 12, 15): 624.0,
    date(2026, 12, 16): 622.0,
    date(2026, 12, 17): 612.0,
    date(2026, 12, 18): 590.0,
    date(2026, 12, 21): 565.0,
}


def test_split_checks_find_a_step_before_the_ex_date(db_session: Session):
    """PRDA (#372): the sync after the ex-date rewrote only its last 7 days, so the bars around
    the ex-date agree and the step sits at 9/10 Dec."""
    stored = _ticker(db_session, "PRDA", PRDA_CLOSES)
    # After a full reload the old bars are on the new scale (Yahoo: 624 on 9 Dec).
    repaired = _ticker(
        db_session,
        "PRDB",
        {d: c / 5 if d < date(2026, 12, 10) else c for d, c in PRDA_CLOSES.items()},
    )
    for t in (stored, repaired):
        store_actions(db_session, t.id, [(PRDA_EX, "split", 5.0)])
    checks = {c.symbol: c for c in split_checks(db_session, [stored, repaired])}
    bad, good = checks["PRDA"], checks["PRDB"]
    assert (bad.status, bad.step_date) == (UNADJUSTED, date(2026, 12, 10))
    assert (bad.prev_close, bad.close) == (3120.0, 640.0)
    assert (good.status, good.step_date) == (CONSISTENT, None)
    assert (good.prev_close, good.close) == (612.0, 590.0)
    prices = db_session.scalars(
        select(DailyPrice.close).where(DailyPrice.ticker_id == stored.id).order_by(DailyPrice.date)
    ).all()
    assert prices == list(PRDA_CLOSES.values())  # detection only


def test_split_checks_ignore_one_odd_bar_before_the_ex_date(db_session: Session):
    """BPFI (#372): Yahoo itself has one low close on the last bar before the 3:2 ex-date."""
    ex = date(2022, 2, 2)
    t = _ticker(
        db_session,
        "BPFI",
        {
            date(2022, 1, 27): 826.6,
            date(2022, 1, 28): 826.6,
            date(2022, 1, 31): 562.1,
            ex: 784.5,
            date(2022, 2, 3): 748.5,
        },
    )
    store_actions(db_session, t.id, [(ex, "split", 1.5)])
    (check,) = split_checks(db_session, [t])
    assert (check.status, check.step_date) == (CONSISTENT, None)


def test_split_checks_ignore_a_normal_drop_before_the_ex_date(db_session: Session):
    closes = [1000.0, 1010.0, 858.5, 730.0, 735.0]  # two limit-down days in a row
    dates = [SPLIT_DAY - timedelta(days=5 - i) for i in range(5)]
    tickers = []
    for symbol, ratio in (("DROP", 5.0), ("DROQ", 2.0), ("DROR", 1.5)):
        t = _ticker(db_session, symbol, {**dict(zip(dates, closes)), SPLIT_DAY: 740.0})
        store_actions(db_session, t.id, [(SPLIT_DAY, "split", ratio)])
        tickers.append(t)
    checks = split_checks(db_session, tickers)
    assert [(c.status, c.step_date) for c in checks] == [(CONSISTENT, None)] * 3


def test_split_checks_search_only_the_bars_before_the_ex_date(db_session: Session):
    """The edge of the search window: a jump ``STEP_LOOKBACK_BARS`` back is found, older is not."""

    def closes(step_back: int) -> dict[date, float]:
        return {
            SPLIT_DAY - timedelta(days=n): 500.0 if n > step_back else 100.0
            for n in range(STEP_LOOKBACK_BARS + 5, -1, -1)
        }

    near = _ticker(db_session, "NEAR", closes(STEP_LOOKBACK_BARS))
    far = _ticker(db_session, "FARR", closes(STEP_LOOKBACK_BARS + 1))
    for t in (near, far):
        store_actions(db_session, t.id, [(SPLIT_DAY, "split", 5.0)])
    checks = {c.symbol: c for c in split_checks(db_session, [near, far])}
    assert checks["NEAR"].step_date == SPLIT_DAY - timedelta(days=STEP_LOOKBACK_BARS)
    assert checks["FARR"].status == CONSISTENT


def test_sync_actions_uses_the_yahoo_symbol_and_survives_a_failure(db_session: Session):
    a = _ticker(db_session, "BBCA", {})
    b = _ticker(db_session, "FAIL", {})
    calls: list[tuple[str, str]] = []

    def fetch(symbol: str, suffix: str):
        calls.append((symbol, suffix))
        if symbol == "FAIL":
            raise RuntimeError("yahoo down")
        return [(SPLIT_DAY, "split", 5.0)]

    result = sync_actions(db_session, [a, b], fetch)
    assert ("BBCA", ".JK") in calls
    assert (result.tickers, result.new_actions, result.failed) == (1, 1, ["FAIL: RuntimeError"])
    assert db_session.scalar(select(func.count()).select_from(CorporateAction)) == 1
    assert [t.symbol for t in select_tickers(db_session, None, ["bbca"])] == ["BBCA"]


def test_actions_endpoint(client: TestClient, db_session: Session):
    t = _ticker(db_session, "BBCA", _around_split(36600.0, 7525.0))
    store_actions(
        db_session, t.id, [(SPLIT_DAY, "split", 5.0), (date(2026, 6, 17), "dividend", 20)]
    )
    db_session.flush()
    r = client.get("/api/v1/tickers/BBCA/actions")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["symbol"] == "BBCA" and body["source"] == "yahoo"
    assert body["actions"] == [
        {"ex_date": "2021-10-13", "action_type": "split", "value": 5.0, "history": "unadjusted"},
        {"ex_date": "2026-06-17", "action_type": "dividend", "value": 20.0, "history": None},
    ]
    assert client.get("/api/v1/tickers/NOPE/actions").status_code == 404


def test_cli_check_exit_code(db_session: Session, monkeypatch):
    t = _ticker(db_session, "BBCA", _around_split(36600.0, 7525.0))
    store_actions(db_session, t.id, [(SPLIT_DAY, "split", 5.0)])
    db_session.commit()
    try:
        monkeypatch.setattr("app.db.database.SessionLocal", lambda: Session(db_session.bind))
        assert cli_main(["check", "--symbols", "BBCA"]) == 2
    finally:
        db_session.execute(CorporateAction.__table__.delete())
        db_session.execute(DailyPrice.__table__.delete())
        db_session.execute(Ticker.__table__.delete())
        db_session.execute(Index.__table__.delete())
        db_session.commit()
