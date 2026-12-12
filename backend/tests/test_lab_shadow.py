"""Shadow paper portfolios and the live leaderboard (#154)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import get_detector
from app.lab.shadow import index_return_pct, live_return_pct, local_date
from app.main import app
from app.models import DailyPrice, Index, MacroObservation, MacroSeries, Ticker
from app.models.signal import SignalEvent, SignalOutcome


def test_live_return_is_signed_and_net() -> None:
    assert live_return_pct("bullish", 105.0, 110.0, 20.0) == pytest.approx(
        (110 / 105 - 1) * 100 - 0.2
    )
    assert live_return_pct("bearish", 95.0, 90.0, 20.0) == pytest.approx((1 - 90 / 95) * 100 - 0.2)


def test_local_date_uses_exchange_zone() -> None:
    ts = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
    assert local_date(ts, "Asia/Jakarta") == date(2026, 12, 11)
    assert local_date(ts, "America/New_York") == date(2026, 12, 10)
    assert local_date(ts, "Not/AZone") == date(2026, 12, 10)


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
        app.dependency_overrides.clear()


def _weekdays(n: int) -> list[date]:
    out, d = [], date(2026, 9, 7)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _at(d: date, hour: int = 11) -> datetime:  # 11:00 UTC = 18:00 WIB, after the IDX close
    return datetime.combine(d, time(hour), tzinfo=timezone.utc)


@pytest.fixture()
def days(db_session: Session) -> list[date]:
    db = db_session
    idx = Index(code="JCI", name="Jakarta")
    db.add(idx)
    db.flush()
    ds = _weekdays(60)
    up = Ticker(symbol="AAAA", index_id=idx.id, timezone="Asia/Jakarta")
    down = Ticker(symbol="BBBB", index_id=idx.id, timezone="Asia/Jakarta")
    db.add_all([up, down])
    db.flush()
    for k, d in enumerate(ds):
        for t, c in ((up, 100.0 + k), (down, 200.0 - k)):
            o = c - 0.5  # the T+1 open differs from the close (#273)
            db.add(DailyPrice(ticker_id=t.id, date=d, open=o, high=c, low=o, close=c, volume=1))
    ms = MacroSeries(code="JKSE", name="JCI", source="yahoo", source_symbol="^JKSE", unit="pts")
    db.add(ms)
    db.flush()
    for k, d in enumerate(ds):
        db.add(MacroObservation(series_id=ms.id, date=d, value=1000.0 + 5 * k))
    pp, mr = get_detector("pocket_pivot"), get_detector("mean_reversion")

    def ev(t, det, k, created, status, exit_bar, close_at_exit):
        entry = (100.0 + k) if t is up else (200.0 - k)
        ret = None if exit_bar is None else (close_at_exit / entry - 1) * 100 - 0.2
        e = SignalEvent(
            ticker_id=t.id,
            detector_id=det.id,
            detector_version=det.version,
            params_hash="p",
            dedup_key=f"{t.symbol}-{k}",
            signal_date=ds[k],
            direction="bullish",
            sub_type="s",
            entry_price=entry,
            created_at=created,
        )
        db.add(e)
        db.flush()
        h = det.grading_config.default_horizon
        db.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=h,
                status=status,
                exit_return_pct=ret,
                exit_bar=exit_bar,
                fee_bps=20.0,
            )
        )

    ev(up, pp, 10, _at(ds[10]), "hit", 20, 130.0)  # live: entry at bar 11 open 110.5
    ev(up, pp, 12, _at(ds[50]), "hit", 20, 132.0)  # backfilled 38 bars later: not live
    ev(up, pp, 14, _at(ds[17]), "hit", 2, 116.0)  # resolved before it was seen
    ev(up, pp, 55, _at(ds[55]), "pending", None, 0.0)
    ev(down, mr, 20, _at(ds[20]), "invalidated", 5, 175.0)  # live loser: open 178.5 -> 175
    db.commit()
    return ds


def test_shadow_leaderboard(client: TestClient, days: list[date]) -> None:
    r = client.get("/api/v1/lab/shadow", params={"as_of": days[-1].isoformat(), "min_trades": 1})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["window_days"] == 90 and j["live_lag_days"] == 5
    rows = {x["detector_id"]: x for x in j["detectors"]}
    pp = rows["pocket_pivot"]
    assert (pp["live_signals"], pp["pending"], pp["window_trades"]) == (3, 1, 1)
    assert pp["resolved_before_entry"] == 1
    # T+1 open entry (#273): 110.5 -> exit-bar close 130
    assert pp["window_expectancy_pct"] == pytest.approx((130 / 110.5 - 1) * 100 - 0.2, abs=1e-4)
    assert pp["window_graded_expectancy_pct"] == pytest.approx(
        (130 / 110 - 1) * 100 - 0.2, abs=1e-4
    )
    # index from the close before the entry bar (bar 10) to the exit bar (bar 30)
    idx = (1150 / 1050 - 1) * 100
    assert pp["window_index_return_pct"] == pytest.approx(idx, abs=1e-4)
    assert pp["window_excess_pct"] == pytest.approx((130 / 110.5 - 1) * 100 - 0.2 - idx, abs=1e-4)
    assert pp["window_index_trades"] == 1
    assert pp["avg_lag_bars"] == 1.0
    assert pp["status"] == "above_zero"
    assert pp["paper"]["trades"] == 1 and pp["paper"]["total_return_pct"] > 0
    mr = rows["mean_reversion"]
    assert mr["status"] == "below_zero"
    assert mr["window_expectancy_pct"] == pytest.approx((175 / 178.5 - 1) * 100 - 0.2, abs=1e-4)
    assert rows["triangle"]["status"] == "no_live_data"
    order = [x["detector_id"] for x in j["detectors"]]
    assert order.index("pocket_pivot") < order.index("mean_reversion") < order.index("triangle")


def test_index_return_window() -> None:
    lv = [(date(2026, 1, d), 100.0 + d) for d in (5, 6, 7, 8)]
    assert index_return_pct(lv, date(2026, 1, 6), date(2026, 1, 8)) == pytest.approx(
        (108 / 105 - 1) * 100
    )
    assert index_return_pct(lv, date(2026, 1, 5), date(2026, 1, 8)) is None  # no prior close


def test_shadow_window_and_sample_flags(client: TestClient, days: list[date]) -> None:
    j = client.get("/api/v1/lab/shadow", params={"as_of": days[-1].isoformat()}).json()
    rows = {x["detector_id"]: x for x in j["detectors"]}
    assert j["min_trades"] == 30
    assert rows["pocket_pivot"]["status"] == "low_sample"  # 1 trade < 30
    later = (days[-1] + timedelta(days=200)).isoformat()
    j = client.get("/api/v1/lab/shadow", params={"as_of": later, "min_trades": 1}).json()
    rows = {x["detector_id"]: x for x in j["detectors"]}
    assert rows["pocket_pivot"]["status"] == "no_live_data"
    assert rows["pocket_pivot"]["paper"]["trades"] == 1  # paper history is not windowed
    assert client.get("/api/v1/lab/shadow", params={"index_code": "XX"}).status_code == 404
    assert (
        client.get("/api/v1/lab/shadow", params={"horizon": 7}).json()["detectors"][0][
            "live_signals"
        ]
        == 0
    )


def test_shadow_rejects_bad_as_of(client: TestClient, days: list[date]) -> None:
    assert client.get("/api/v1/lab/shadow", params={"as_of": "2026-02-30"}).status_code == 400
    assert client.get("/api/v1/lab/shadow", params={"as_of": "1700000000"}).status_code == 422


def test_shadow_exit_survives_split_adjustment(
    client: TestClient, db_session: Session, days: list[date]
) -> None:
    """#270: a later split adjustment rescales the bars but not the stored entry_price."""
    params = {"as_of": days[-1].isoformat(), "min_trades": 1}
    before = {
        x["detector_id"]: x["window_expectancy_pct"]
        for x in client.get("/api/v1/lab/shadow", params=params).json()["detectors"]
    }
    for p in db_session.query(DailyPrice).all():  # 10:1 adjustment of the whole history
        p.open, p.high, p.low, p.close = p.open / 10, p.high / 10, p.low / 10, p.close / 10
    db_session.commit()
    after = {
        x["detector_id"]: x["window_expectancy_pct"]
        for x in client.get("/api/v1/lab/shadow", params=params).json()["detectors"]
    }
    assert after["pocket_pivot"] == pytest.approx((130 / 110.5 - 1) * 100 - 0.2, abs=1e-4)
    assert after["mean_reversion"] == pytest.approx((175 / 178.5 - 1) * 100 - 0.2, abs=1e-4)
    assert after == pytest.approx(before, abs=1e-4)


def test_shadow_index_return_falls_back_to_exchange_index(
    client: TestClient, db_session: Session, days: list[date]
) -> None:
    """#290: LQ45-home tickers get the JCI (JKSE) index return instead of none."""
    idx = db_session.execute(select(Index).where(Index.code == "JCI")).scalar_one()
    idx.code = "LQ45"
    db_session.commit()
    r = client.get("/api/v1/lab/shadow", params={"as_of": days[-1].isoformat(), "min_trades": 1})
    assert r.status_code == 200, r.text
    pp = {x["detector_id"]: x for x in r.json()["detectors"]}["pocket_pivot"]
    assert pp["window_index_trades"] == 1
    assert pp["window_index_return_pct"] == pytest.approx((1150 / 1050 - 1) * 100, abs=1e-4)


@pytest.mark.parametrize(("symbol", "benchmarked"), [("SPY", True), ("GLD", False)])
def test_shadow_non_equity_etf_gets_no_index_return(
    client: TestClient, db_session: Session, days: list[date], symbol: str, benchmarked: bool
) -> None:
    """#142 (Mirabel): a commodity ETF gets no S&P 500 return; an equity ETF keeps it."""
    idx = db_session.execute(select(Index).where(Index.code == "JCI")).scalar_one()
    idx.code, idx.exchange = "US_ETF", "US"
    t = db_session.execute(select(Ticker).where(Ticker.symbol == "AAAA")).scalar_one()
    t.symbol, t.exchange, t.asset_class = symbol, "US", "etf"
    ms = db_session.execute(select(MacroSeries).where(MacroSeries.code == "JKSE")).scalar_one()
    ms.code = "SPX"
    db_session.commit()
    r = client.get("/api/v1/lab/shadow", params={"as_of": days[-1].isoformat(), "min_trades": 1})
    assert r.status_code == 200, r.text
    pp = {x["detector_id"]: x for x in r.json()["detectors"]}["pocket_pivot"]
    if benchmarked:
        assert pp["window_index_trades"] == 1
        assert pp["window_index_return_pct"] == pytest.approx((1150 / 1050 - 1) * 100, abs=1e-4)
    else:
        assert pp["window_index_trades"] == 0
        assert pp["window_index_return_pct"] is None and pp["window_excess_pct"] is None
