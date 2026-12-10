"""Market regime (#144): the pure classifier, storage, the validation report and the API."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, MacroObservation, MacroSeries, Ticker
from app.models.regime import MarketRegime
from app.regime.classifier import RegimeParams, classify, confirm, flips_per_year, raw_state
from app.regime.service import INDEX_SERIES, RegimeError, compute, validate

P = RegimeParams()


def days(n: int, start: date = date(2015, 1, 1)) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def trend(first: float, last: float, n: int = 400) -> pd.Series:
    """A straight trend with a +-1% zigzag that shrinks over time, so realized volatility falls
    and its percentile stays low (no crisis or volatile tags)."""
    amp = np.linspace(0.01, 0.002, n) * np.where(np.arange(n) % 2 == 0, 1.0, -1.0)
    return pd.Series(np.linspace(first, last, n) * (1 + amp), index=days(n))


# --- pure rules ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("close", "sma200", "slope", "vol", "breadth", "expected"),
    [
        (90, None, 1, 50, 0.6, None),  # no SMA200 yet
        (90, 100, 1, 95, 0.6, "crisis"),  # crisis wins over bear
        (90, 100, -1, 95, 0.6, "crisis"),
        (90, 100, -1, 50, 0.6, "bear"),
        (110, 100, 1, 80, 0.6, "bull_volatile"),
        (110, 100, 1, 50, 0.6, "bull"),
        (110, 100, 1, 50, 0.4, "neutral"),  # weak breadth
        (110, 100, 1, 50, None, "bull"),  # breadth unknown -> trend and slope only
        (110, 100, -1, 50, 0.6, "neutral"),  # above SMA200 but SMA50 falling
        (90, 100, 1, 50, 0.6, "neutral"),  # below SMA200 but SMA50 rising
        (110, 100, 1, None, 0.6, "bull"),  # no vol percentile -> vol gates fail
        (110, 100, None, 80, 0.6, "bull_volatile"),
    ],
)
def test_raw_state_rules(close, sma200, slope, vol, breadth, expected) -> None:
    assert raw_state(close, sma200, slope, vol, breadth, P) == expected


def test_hysteresis_needs_three_days() -> None:
    raw = [None, "bull", "bull", "bear", "bear", "bull", "bear", "bear", "bear", "bear"]
    assert confirm(raw, 3) == [
        None,
        "bull",  # first state is taken at once
        "bull",
        "bull",
        "bull",
        "bull",
        "bull",
        "bull",
        "bear",  # third bear in a row
        "bear",
    ]


def test_flips_per_year() -> None:
    ds = days(731)
    states = ["bull"] * 365 + ["bear"] * 366
    assert flips_per_year(states, ds) == pytest.approx(1 / 2.0, rel=0.01)
    assert flips_per_year(["bull"], ds[:1]) is None


def test_classify_is_causal() -> None:
    rng = np.random.default_rng(0)
    closes = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 700))), index=days(700))
    full = classify(closes)
    cut = classify(closes.iloc[:600])
    assert [(d.raw_state, d.state) for d in full[:600]] == [(d.raw_state, d.state) for d in cut]
    assert full[198].sma200 is None and full[199].sma200 is not None
    assert full[250].vol_pct is None  # needs 20 + 252 bars
    assert all(d.vol_pct is not None for d in full[300:])


def test_classify_trends() -> None:
    up = trend(100, 300)
    assert classify(up)[-1].state == "bull"
    down = trend(300, 100)
    assert classify(down)[-1].state == "bear"


# --- storage, validation and API against PostgreSQL ------------------------------------------


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def seed_index(db: Session, closes: pd.Series, code: str = "JCI") -> Index:
    index = Index(code=code, name=code, yfinance_suffix=".JK")
    db.add(index)
    series = MacroSeries(
        code=INDEX_SERIES[code], name="x", source="yahoo", source_symbol="^X", unit="index"
    )
    db.add(series)
    db.flush()
    db.add_all(
        MacroObservation(series_id=series.id, date=d, value=float(v)) for d, v in closes.items()
    )
    db.commit()
    return index


def seed_members(db: Session, index: Index, n: int, ds: list[date], above: int) -> None:
    """``n`` members over ``ds``; the first ``above`` end above their 50-day mean."""
    for i in range(n):
        t = Ticker(symbol=f"T{i:02d}", index_id=index.id)
        db.add(t)
        db.flush()
        path = np.linspace(100, 150, len(ds)) if i < above else np.linspace(150, 100, len(ds))
        db.add_all(DailyPrice(ticker_id=t.id, date=d, close=float(c)) for d, c in zip(ds, path))
    db.commit()


def test_compute_stores_and_recomputes(db_session: Session) -> None:
    ds = days(400)
    index = seed_index(db_session, trend(100, 300))
    seed_members(db_session, index, 20, ds[-60:], above=8)  # 40% breadth on the last 11 days

    computed = compute(db_session, "jci")
    rows = db_session.scalars(select(MarketRegime).order_by(MarketRegime.date)).all()
    assert len(rows) == len(computed) == 400
    assert rows[-1].breadth == pytest.approx(0.4)
    assert rows[-1].raw_state == "neutral"  # breadth below 50% stops bull
    assert rows[-12].breadth is None and rows[-12].raw_state == "bull"
    assert rows[-1].state == "neutral"  # 11 neutral days in a row confirm

    compute(db_session, "JCI")  # idempotent upsert
    assert db_session.query(MarketRegime).count() == 400


def test_compute_errors(db_session: Session) -> None:
    with pytest.raises(RegimeError, match="unknown index"):
        compute(db_session, "NOPE")
    db_session.add(Index(code="JCI", name="JCI", yfinance_suffix=".JK"))
    db_session.commit()
    with pytest.raises(RegimeError, match="app.macro sync"):
        compute(db_session, "JCI")
    with pytest.raises(RegimeError, match="regime_version"):
        compute(db_session, "JCI", "9.9.9")


def test_validate_report(db_session: Session) -> None:
    seed_index(db_session, trend(100, 300))
    compute(db_session, "JCI")
    report = validate(db_session, "JCI", since=date(2015, 1, 1))
    assert report["distribution"]["bull"] == pytest.approx(1.0)
    assert report["flips_per_year"] == 0
    assert report["checks"]["no_state_above_60pct"] is False
    assert report["passed"] is False
    assert report["baseline_excess_by_regime"] == []
    assert report["breadth_coverage"] == 0


def test_api(db_session: Session) -> None:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        client = TestClient(app)
        assert client.get("/api/v1/market/regime?index_code=NOPE").status_code == 404
        seed_index(db_session, trend(300, 100))
        assert client.get("/api/v1/market/regime").json()["latest"] is None
        compute(db_session, "JCI")

        body = client.get("/api/v1/market/regime?index_code=jci").json()
        assert body["index_code"] == "JCI"
        assert body["regime_version"] == "1.0.0"
        assert body["validated"] is False
        assert body["latest"]["state"] == "bear"
        assert body["latest"]["date"] == days(400)[-1].isoformat()
        assert len(body["history"]) == 400 - 199  # untagged warm-up days are left out

        part = client.get("/api/v1/market/regime?start=2016-01-01&end=2016-01-31").json()
        assert [d["date"] for d in part["history"]][0] == "2016-01-01"
        assert len(part["history"]) == 31
        assert client.get("/api/v1/market/regime?version=0.1").status_code == 400
        assert (
            client.get("/api/v1/market/regime?start=2016-02-01&end=2016-01-01").status_code == 400
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
