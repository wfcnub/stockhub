"""Market regime (#144): the pure classifier, storage, the validation report and the API."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import get_db
from app.main import app
from app.models import DailyPrice, Index, MacroObservation, MacroSeries, Ticker
from app.models.regime import MarketRegime
from app.models.signal import SignalEvent, SignalOutcome
from app.regime import __main__ as regime_cli
from app.regime.classifier import RegimeParams, classify, confirm, flips_per_year, raw_state
from app.regime.report import (
    MIN_EPISODES,
    SPLIT,
    SignalExcess,
    episode_bootstrap,
    episodes,
    regime_cells,
)
from app.regime.service import INDEX_SERIES, RegimeError, _signal_excess, compute, validate
from app.routers.regime import DEFAULT_WINDOW_DAYS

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


def test_cli_compute_skips_indexes_not_onboarded(
    migrated_url: str, db_session: Session, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    """Default run: NDX/SP500 absent from ``indexes`` are skipped, JCI computes, exit 0."""
    engine = create_engine(migrated_url)
    monkeypatch.setattr(regime_cli, "SessionLocal", sessionmaker(bind=engine))
    try:
        assert regime_cli.main(["compute"]) == 1  # nothing onboarded: none computed
        seed_index(db_session, trend(100, 300))
        with caplog.at_level("WARNING", logger="app.regime"):
            assert regime_cli.main(["compute"]) == 0
        assert "NDX: not in indexes yet, skipped" in caplog.text
        assert "SP500: not in indexes yet, skipped" in caplog.text
        assert db_session.query(MarketRegime).count() == 400
        assert regime_cli.main(["compute", "--index", "NDX"]) == 1  # explicit unknown fails
        assert regime_cli.main(["compute", "--index", "JCI"]) == 0
        # A real failure of an onboarded index still fails the default run.
        db_session.add(Index(code="SP500", name="SP500", yfinance_suffix=""))
        db_session.commit()
        assert regime_cli.main(["compute"]) == 1  # SP500 has no SPX observations
    finally:
        engine.dispose()


def test_validate_splits_breadth_and_applies_gates_to_covered_period(db_session: Session) -> None:
    ds = days(400)
    index = seed_index(db_session, trend(100, 300))
    seed_members(db_session, index, 20, ds[-60:], above=20)  # breadth on the last 11 days only
    compute(db_session, "JCI")
    report = validate(db_session, "JCI", since=date(2015, 1, 1))

    covered, pre = report["with_breadth"], report["without_breadth"]
    assert covered["tagged_days"] == 11
    assert pre["tagged_days"] == 400 - 199 - 11
    assert covered["from"] > pre["to"]
    assert covered["distribution"]["bull"] == pytest.approx(1.0)
    assert report["checks"]["no_state_above_60pct"] is False  # gate applies to covered days
    assert report["checks"]["has_breadth_rows"] is True
    assert report["passed"] is False
    assert report["series_max_gap_days"] == 1  # no missing session in the index level
    assert report["outcomes"]["verdict"] == "badge_only"
    assert report["outcomes"]["cells"] == []


def test_validate_without_breadth_cannot_pass(db_session: Session) -> None:
    seed_index(db_session, trend(100, 300))
    compute(db_session, "JCI")
    report = validate(db_session, "JCI")
    assert report["with_breadth"]["tagged_days"] == 0
    assert report["checks"]["has_breadth_rows"] is False
    assert report["passed"] is False


def test_series_gap_is_reported(db_session: Session) -> None:
    closes = trend(100, 300)
    seed_index(db_session, closes.drop(closes.index[250:253]))  # three missing sessions
    compute(db_session, "JCI")
    assert validate(db_session, "JCI")["series_max_gap_days"] == 4


# --- report rule (pure) ----------------------------------------------------------------------


def _signals(state_days: list[date], per_day: int, excess: float, name: str = "s"):
    return [
        SignalExcess(d, "det", name, excess + 0.01 * k) for d in state_days for k in range(per_day)
    ]


def _tagged_alternating(start: date, n_episodes: int, length: int):
    """Episodes alternate bull/bear every ``length`` days; returns the tagged list."""
    ds, states = [], []
    d = start
    for e in range(n_episodes):
        for _ in range(length):
            ds.append(d)
            states.append("bull" if e % 2 == 0 else "bear")
            d += timedelta(days=1)
    return episodes(ds, states)


def test_episodes_group_consecutive_states() -> None:
    ds = days(6)
    assert [e for _, _, e in episodes(ds, [None, "a", "a", "b", "a", "a"])] == [0, 0, 1, 2, 2]


def test_episode_bootstrap_ci_is_wide_with_few_episodes() -> None:
    rng = np.random.default_rng(1)
    vals = [1.0] * 50 + [-1.0] * 50
    wide = episode_bootstrap(vals, [0] * 50 + [1] * 50, 0.05, rng)
    narrow = episode_bootstrap(vals, list(range(100)), 0.05, np.random.default_rng(1))
    assert wide[3] == 2 and narrow[3] == 100
    assert (wide[2] - wide[1]) > (narrow[2] - narrow[1])


def test_rule_requires_both_halves_and_episodes() -> None:
    # 2021-2025 in 15 episodes of 120 days; bull (even) and bear (odd) alternate.
    tagged = _tagged_alternating(date(2021, 1, 1), 15, 120)
    bull_days = [d for d, s, _ in tagged if s == "bull"]
    first = [d for d in bull_days if d < SPLIT]
    second = [d for d in bull_days if d >= SPLIT]
    assert len({e for d, s, e in tagged if s == "bull" and d < SPLIT}) >= MIN_EPISODES
    assert len({e for d, s, e in tagged if s == "bull" and d >= SPLIT}) >= MIN_EPISODES

    # Same positive excess in both halves, small spread across episodes: separates.
    sigs = [
        SignalExcess(d, "det", "s", 2.0 + 0.1 * ((i * 7) % 5))
        for i, d in enumerate(first[::3] + second[::3])
    ]
    out = regime_cells(tagged, sigs)
    cell = out["cells"][0]
    assert cell["regime"] == "bull" and cell["enough_evidence"] and cell["separates"]
    assert out["verdict"] == "bucket_key_candidate"

    # Opposite sign in the second half: not a separation.
    flip = [
        SignalExcess(d, "det", "s", 2.0 + 0.1 * ((i * 7) % 5)) for i, d in enumerate(first[::3])
    ] + [SignalExcess(d, "det", "s", -2.0 - 0.1 * ((i * 7) % 5)) for i, d in enumerate(second[::3])]
    out = regime_cells(tagged, flip)
    assert out["cells"][0]["enough_evidence"] and not out["cells"][0]["separates"]
    assert out["verdict"] == "badge_only"


def test_rule_needs_episodes_and_sample_in_each_half() -> None:
    tagged = _tagged_alternating(date(2021, 1, 1), 15, 120)
    first_only = [d for d, s, _ in tagged if s == "bull" and d < SPLIT]
    out = regime_cells(tagged, _signals(first_only[::2], 1, 3.0))
    cell = out["cells"][0]
    assert cell["halves"]["second"]["n"] == 0
    assert not cell["enough_evidence"] and not cell["separates"]

    # Plenty of signals but all in one episode of each half: not enough episodes.
    one_ep = [d for d, s, e in tagged if e == 0][:40] + [d for d, s, e in tagged if e == 10][:40]
    cell2 = regime_cells(tagged, _signals(one_ep, 1, 3.0))["cells"][0]
    assert cell2["halves"]["first"]["episodes"] == 1
    assert not cell2["enough_evidence"] and not cell2["separates"]


def test_multiple_testing_correction_scales_with_cells() -> None:
    tagged = _tagged_alternating(date(2021, 1, 1), 15, 120)
    ds = [d for d, _, _ in tagged]
    sigs = [SignalExcess(d, f"det{k}", "s", 1.0) for k in range(10) for d in ds[::50]]
    rule = regime_cells(tagged, sigs)["rule"]
    assert rule["cells"] == 20  # 10 detectors x 2 regimes
    assert rule["alpha_corrected"] == pytest.approx(0.05 / 20)


def test_api(db_session: Session) -> None:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        client = TestClient(app)
        assert client.get("/api/v1/market/regime?index_code=NOPE").status_code == 404
        missing = client.get("/api/v1/market/regime?index_code=NDX")
        assert missing.status_code == 404
        assert "not onboarded yet" in missing.json()["detail"]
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


def test_api_default_window(db_session: Session) -> None:
    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        client = TestClient(app)
        ds = days(800)
        seed_index(db_session, trend(300, 100, 800))
        compute(db_session, "JCI")

        body = client.get("/api/v1/market/regime").json()
        dates = [d["date"] for d in body["history"]]
        assert dates[-1] == ds[-1].isoformat() == body["latest"]["date"]
        assert dates[0] == (ds[-1] - timedelta(days=DEFAULT_WINDOW_DAYS)).isoformat()
        assert len(dates) == DEFAULT_WINDOW_DAYS + 1

        end = ds[700]
        part = client.get(f"/api/v1/market/regime?end={end.isoformat()}").json()
        assert part["history"][0]["date"] == (end - timedelta(days=DEFAULT_WINDOW_DAYS)).isoformat()
        assert part["latest"]["date"] == end.isoformat()

        full = client.get("/api/v1/market/regime?start=2015-01-01").json()
        assert len(full["history"]) == 800 - 199  # explicit start: everything tagged
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_signal_excess_pairs_each_closed_signal_with_its_baseline(db_session: Session) -> None:
    ds = days(200)
    index = seed_index(db_session, trend(100, 300))
    other = Index(code="SP500", name="x", yfinance_suffix="")
    db_session.add(other)
    db_session.flush()
    seed_members(db_session, index, 1, ds, above=1)  # T00: closes 100 -> 150
    stray = Ticker(symbol="OTHER", index_id=other.id)
    db_session.add(stray)
    db_session.flush()
    t = db_session.scalar(select(Ticker).where(Ticker.symbol == "T00"))
    assert t is not None

    def event(tid: int, key: str, direction: str, status: str, exit_ret: float | None) -> None:
        e = SignalEvent(
            ticker_id=tid,
            detector_id="divergence",
            detector_version="1.0.0",
            params_hash="p",
            dedup_key=key,
            signal_date=ds[150],
            direction=direction,
            sub_type="BULLISH_CONFIRMED",
            entry_price=100.0,
            geometry={},
            context={"strategy_type": "BULLISH_CONFIRMED"},
            bucket={},
        )
        db_session.add(e)
        db_session.flush()
        db_session.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=20,
                status=status,
                exit_return_pct=exit_ret,
                fee_bps=40.0,
            )
        )

    event(t.id, "a", "bullish", "hit", 5.0)
    event(t.id, "b", "bearish", "miss", -1.0)
    event(t.id, "c", "bullish", "pending", None)  # still open: not counted
    event(stray.id, "d", "bullish", "hit", 9.0)  # other index: not counted
    db_session.commit()

    # #302: the median of the 20-bar returns that end before the signal bar (ends 20..149).
    closes = np.linspace(100, 150, 200)
    med20 = float(np.median((closes[20:150] - closes[:130]) / closes[:130] * 100.0))
    got = sorted(x.excess_pct for x in _signal_excess(db_session, index, 20))
    assert got == pytest.approx(sorted([5.0 - (med20 - 0.4), -1.0 - (-med20 - 0.4)]), rel=1e-5)
