"""Strategy lab (#153): pure simulation and the audit endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import get_detector
from app.lab.engine import Candidate, cagr_pct, monthly_returns, simulate, trade_stats
from app.main import app
from app.models import DailyPrice, Index, MacroObservation, MacroSeries, Ticker
from app.models.signal import SignalEvent, SignalOutcome

D0 = date(2025, 1, 6)


def cand(
    eid: int,
    sym: str,
    entry: int,
    exit_: int,
    ret: float,
    rule: int = 0,
    base: date = D0,
    tier: str | None = None,
) -> Candidate:
    return Candidate(
        liquidity_tier=tier,
        event_id=eid,
        symbol=sym,
        rule_index=rule,
        detector_id="d",
        sub_type="s",
        direction="bullish",
        entry_date=base + timedelta(days=entry),
        exit_date=base + timedelta(days=exit_),
        exit_bar=exit_ - entry,
        return_pct=ret,
    )


# ----------------------------------------------------------------------------- engine


def test_slots_compound_and_drawdown() -> None:
    # Two slots: A +10% on half the book, then B -20% on half of 105.
    res = simulate([cand(1, "A", 0, 5, 10.0), cand(2, "B", 6, 9, -20.0)], max_positions=2)
    assert [c.event_id for c in res.taken] == [1, 2]
    assert res.equity[0][1] == pytest.approx(105.0)
    assert res.final_equity == pytest.approx(105.0 - 52.5 * 0.2)
    assert res.max_drawdown_pct == pytest.approx((94.5 / 105.0 - 1) * 100)


def test_capacity_and_same_ticker_skips() -> None:
    cands = [
        cand(1, "A", 0, 10, 1.0),
        cand(2, "A", 1, 5, 1.0),  # A still held
        cand(3, "B", 2, 6, 1.0),
        cand(4, "C", 3, 7, 1.0),  # both slots busy
        cand(5, "C", 10, 12, 1.0),  # A exits on day 10 first, so a slot is free
    ]
    res = simulate(cands, max_positions=2)
    assert [c.event_id for c in res.taken] == [1, 3, 5]
    assert (res.skipped_same_ticker, res.skipped_capacity) == (1, 1)
    res2 = simulate(cands, max_positions=5, one_per_ticker=False)
    assert len(res2.taken) == 5


def test_loss_is_capped_at_the_slot() -> None:
    res = simulate([cand(1, "A", 0, 3, -150.0)], max_positions=1)  # a short that tripled
    assert res.final_equity == 0.0


def test_same_day_tie_break_is_tier_then_seeded_hash() -> None:
    """#272: no alphabetical preference; the more liquid signal wins a same-day tie."""
    a = cand(1, "AAAA", 0, 5, 1.0, rule=0, tier="low")
    z = cand(2, "ZZZZ", 0, 5, 1.0, rule=1, tier="high")
    res = simulate([a, z], max_positions=1)
    assert [c.event_id for c in res.taken] == [2]
    assert res.skipped_capacity_by_rule == {0: 1}
    # Equal tiers: the winner follows a seeded hash, so across seeds both names get picked.
    same = [cand(k, f"S{k:03d}", 0, 5, 1.0, tier="mid") for k in range(1, 9)]
    winners = {simulate(same, max_positions=1, seed=seed).taken[0].symbol for seed in range(20)}
    assert len(winners) > 1
    assert (
        simulate(same, max_positions=1, seed=3).taken
        == simulate(same, max_positions=1, seed=3).taken
    )


def test_capped_short_losses_are_counted() -> None:
    res = simulate([cand(1, "A", 0, 3, -150.0), cand(2, "B", 0, 3, -20.0)], max_positions=2)
    assert res.capped_trades == 1


def test_stats_monthly_and_cagr() -> None:
    s = trade_stats([2.0, -1.0, 3.0], [5, 5, 10])
    assert s["n"] == 3 and s["win_rate"] == pytest.approx(2 / 3)
    assert s["profit_factor"] == pytest.approx(5.0)
    assert trade_stats([], [])["win_rate"] is None
    eq = [(date(2025, 1, 20), 110.0, 0.0), (date(2025, 3, 5), 99.0, -10.0)]
    months = monthly_returns(eq, [date(2025, 1, 20), date(2025, 3, 5)], date(2025, 1, 6))
    assert [(m["month"], round(float(m["return_pct"]), 6), m["trades"]) for m in months] == [
        (1, 10.0, 1),
        (2, 0.0, 0),
        (3, -10.0, 1),
    ]
    assert cagr_pct(110.0, date(2025, 1, 1), date(2025, 2, 1)) is None
    assert cagr_pct(121.0, date(2024, 1, 1), date(2026, 1, 1)) == pytest.approx(10.0, abs=0.01)


# ----------------------------------------------------------------------------- API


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
    out, d = [], date(2025, 1, 6)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


@pytest.fixture()
def stored(db_session: Session) -> list[date]:
    db = db_session
    idx = Index(code="JCI", name="Jakarta")
    db.add(idx)
    db.flush()
    days = _weekdays(80)
    pp = get_detector("pocket_pivot")
    mr = get_detector("mean_reversion")
    tickers = {}
    for sym in ("AAAA", "BBBB"):
        t = Ticker(symbol=sym, index_id=idx.id)
        db.add(t)
        db.flush()
        tickers[sym] = t
        for d in days:
            db.add(DailyPrice(ticker_id=t.id, date=d, open=1, high=1, low=1, close=1, volume=1))

    def ev(sym, det, day, bucket, status, ret, exit_bar, sub="s", tier="high"):
        e = SignalEvent(
            ticker_id=tickers[sym].id,
            detector_id=det.id,
            detector_version=det.version,
            params_hash="p",
            dedup_key=f"{sym}-{det.id}-{day}",
            signal_date=days[day],
            direction="bullish",
            sub_type=sub,
            entry_price=1.0,
            bucket=bucket,
            liquidity_tier=tier,
        )
        db.add(e)
        db.flush()
        db.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=20,
                status=status,
                exit_return_pct=ret,
                net_return_pct=None if ret is None else ret + 1.0,
                exit_bar=exit_bar,
                fee_bps=0.0,
            )
        )

    ev("AAAA", pp, 0, {"volume_tier": "high", "extension_tier": "tight"}, "hit", 4.0, 20)
    ev("BBBB", pp, 5, {"volume_tier": "normal", "extension_tier": "tight"}, "miss", -2.0, 20)
    ev("AAAA", mr, 30, {"direction": "bullish", "trend": "with_trend"}, "invalidated", -3.0, 4)
    ev("BBBB", mr, 70, {"direction": "bullish", "trend": "with_trend"}, "pending", None, None)
    ev("BBBB", pp, 40, {"volume_tier": "high"}, "hit", 1.0, 20, tier="low")
    db.commit()
    return days


def test_audit_combines_rules(client: TestClient, stored: list[date]) -> None:
    body = {
        "rules": [{"detector_id": "pocket_pivot"}, {"detector_id": "mean_reversion"}],
        "index_code": "jci",
        "max_positions": 2,
    }
    r = client.post("/api/v1/lab/audit", json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["matched"], j["pending"]) == (5, 1)
    assert j["taken"]["n"] == 4
    assert [t["exit_date"] for t in j["trades"]] == [
        stored[20].isoformat(),
        stored[25].isoformat(),
        stored[34].isoformat(),
        stored[60].isoformat(),
    ]
    assert [(x["detector_id"], x["matched"], x["taken"]["n"]) for x in j["rules"]] == [
        ("pocket_pivot", 3, 3),
        ("mean_reversion", 2, 1),
    ]
    assert j["equity"][0]["date"] == stored[20].isoformat()
    assert j["portfolio"]["first_entry"] == stored[0].isoformat()
    assert sum(m["trades"] for m in j["monthly"]) == 4
    assert j["portfolio"]["max_drawdown_pct"] < 0


def test_audit_filters(client: TestClient, stored: list[date]) -> None:
    def run(**kw):
        r = client.post(
            "/api/v1/lab/audit", json={"rules": [{"detector_id": "pocket_pivot"}], **kw}
        )
        assert r.status_code == 200, r.text
        return r.json()

    rule = {"detector_id": "pocket_pivot", "bucket": {"volume_tier": ["high"]}}
    j = client.post("/api/v1/lab/audit", json={"rules": [rule]}).json()
    assert j["matched"] == 2
    assert run(liquidity_tiers=["low"])["matched"] == 1
    assert run(start=stored[3].isoformat(), end=stored[10].isoformat())["matched"] == 1
    assert run(exit="horizon")["all_signals"]["avg_return_pct"] == pytest.approx(2.0)


@pytest.mark.parametrize(
    ("body", "code", "needle"),
    [
        ({"rules": [{"detector_id": "nope"}]}, 404, "Unknown detector"),
        ({"rules": [{"detector_id": "pocket_pivot"}], "index_code": "XX"}, 404, "not found"),
        ({"rules": [{"detector_id": "pocket_pivot", "bucket": {"zzz": ["a"]}}]}, 400, "zzz"),
        ({"rules": [{"detector_id": "pocket_pivot"}], "horizon": 7}, 400, "horizon 7"),
        (
            {
                "rules": [{"detector_id": "pocket_pivot"}],
                "start": "2025-02-01",
                "end": "2025-01-01",
            },
            400,
            "start",
        ),
    ],
)
def test_audit_errors(client: TestClient, stored: list[date], body, code, needle) -> None:
    r = client.post("/api/v1/lab/audit", json=body)
    assert r.status_code == code
    assert needle in r.json()["detail"]


def test_audit_empty(client: TestClient, stored: list[date]) -> None:
    j = client.post("/api/v1/lab/audit", json={"rules": [{"detector_id": "triangle"}]}).json()
    assert j["matched"] == 0 and j["equity"] == [] and j["monthly"] == []
    assert j["portfolio"]["total_return_pct"] == 0.0 and j["portfolio"]["cagr_pct"] is None


def test_horizon_exit_has_no_look_ahead(
    client: TestClient, db_session: Session, stored: list[date]
) -> None:
    """#269: exit=horizon books the bar-H return, so an invalidated trade exits at bar H."""
    mr = get_detector("mean_reversion")
    tid = db_session.query(Ticker.id).filter(Ticker.symbol == "AAAA").scalar()
    # Invalidated on bar 2, but bar H has not printed yet: no net_return_pct.
    e = SignalEvent(
        ticker_id=tid,
        detector_id=mr.id,
        detector_version=mr.version,
        params_hash="p",
        dedup_key="late-invalidated",
        signal_date=stored[75],
        direction="bullish",
        sub_type="s",
        entry_price=1.0,
        bucket={"direction": "bullish", "trend": "with_trend"},
        liquidity_tier="high",
    )
    db_session.add(e)
    db_session.flush()
    db_session.add(
        SignalOutcome(
            event_id=e.id,
            horizon_bars=20,
            status="invalidated",
            exit_return_pct=-3.0,
            net_return_pct=None,
            exit_bar=2,
            fee_bps=0.0,
        )
    )
    db_session.commit()

    def run(exit_mode: str) -> dict:
        body = {"rules": [{"detector_id": "mean_reversion"}], "exit": exit_mode}
        r = client.post("/api/v1/lab/audit", json=body)
        assert r.status_code == 200, r.text
        return r.json()

    hz = run("horizon")
    (t,) = hz["trades"]
    assert t["entry_date"] == stored[30].isoformat()
    assert t["exit_date"] == stored[50].isoformat()  # H = 20 bars after entry, not bar 4
    assert t["exit_bar"] == 20 and t["return_pct"] == pytest.approx(-2.0)
    assert hz["taken"]["avg_hold_bars"] == 20
    assert (hz["matched"], hz["pending"]) == (3, 2)  # ungraded + invalidated without bar H

    inv = run("invalidation")
    exits = {x["entry_date"]: (x["exit_date"], x["exit_bar"]) for x in inv["trades"]}
    assert exits[stored[30].isoformat()] == (stored[34].isoformat(), 4)
    assert exits[stored[75].isoformat()] == (stored[77].isoformat(), 2)
    assert (inv["matched"], inv["pending"]) == (3, 1)


def test_audit_benchmark_and_rule_skips(
    client: TestClient, db_session: Session, stored: list[date]
) -> None:
    """#272: index buy-and-hold over the same dates, excess return, per-rule skips."""
    ms = MacroSeries(code="JKSE", name="JCI", source="yahoo", source_symbol="^JKSE", unit="pts")
    db_session.add(ms)
    db_session.flush()
    for k, d in enumerate(stored):
        db_session.add(MacroObservation(series_id=ms.id, date=d, value=1000.0 + 10 * k))
    db_session.commit()
    body = {
        "rules": [{"detector_id": "pocket_pivot"}, {"detector_id": "mean_reversion"}],
        "max_positions": 1,
    }
    r = client.post("/api/v1/lab/audit", json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    b = j["benchmark"]
    assert (b["index_code"], b["series"]) == ("JCI", "JKSE")
    assert b["start"] == stored[0].isoformat()
    last = j["portfolio"]["last_exit"]
    k_last = [d.isoformat() for d in stored].index(last)
    assert b["total_return_pct"] == pytest.approx(((1000 + 10 * k_last) / 1000 - 1) * 100)
    assert j["portfolio"]["excess_total_return_pct"] == pytest.approx(
        j["portfolio"]["total_return_pct"] - b["total_return_pct"], abs=1e-3
    )
    assert [p["date"] for p in b["equity"]] == [p["date"] for p in j["equity"]]
    # One slot: BBBB (day 5) is skipped while AAAA (day 0 to 20) is held.
    assert [x["skipped_capacity"] for x in j["rules"]] == [1, 0]
    assert j["portfolio"]["skipped_capacity"] == 1
    assert j["portfolio"]["capped_trades"] == 0 and j["seed"] == 0


def test_audit_benchmark_absent_without_index_series(
    client: TestClient, stored: list[date]
) -> None:
    j = client.post("/api/v1/lab/audit", json={"rules": [{"detector_id": "pocket_pivot"}]}).json()
    assert j["benchmark"] is None and j["portfolio"]["excess_total_return_pct"] is None


@pytest.fixture()
def across_split(db_session: Session) -> None:
    """One pocket-pivot signal on each side of the 2023/2024 split, plus one in 2025."""
    db = db_session
    idx = Index(code="JCI", name="Jakarta")
    db.add(idx)
    db.flush()
    t = Ticker(symbol="AAAA", index_id=idx.id)
    db.add(t)
    db.flush()
    days, d = [], date(2023, 12, 18)
    while len(days) < 400:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    for day in days:
        db.add(DailyPrice(ticker_id=t.id, date=day, open=1, high=1, low=1, close=1, volume=1))
    pp = get_detector("pocket_pivot")
    for i, ret in ((3, 4.0), (10, -2.0), (300, 1.0)):  # 2023-12-21, 2024-01-02, 2025-02
        e = SignalEvent(
            ticker_id=t.id,
            detector_id=pp.id,
            detector_version=pp.version,
            params_hash="p",
            dedup_key=f"AAAA-{i}",
            signal_date=days[i],
            direction="bullish",
            sub_type="s",
            entry_price=1.0,
            bucket={"volume_tier": "high"},
            liquidity_tier="high",
        )
        db.add(e)
        db.flush()
        db.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=20,
                status="hit" if ret > 0 else "miss",
                exit_return_pct=ret,
                net_return_pct=ret,
                exit_bar=2,
                fee_bps=0.0,
            )
        )
    db.commit()


def test_audit_split_returns_both_halves(client: TestClient, across_split: None) -> None:
    body = {"rules": [{"detector_id": "pocket_pivot"}], "index_code": "JCI"}
    plain = client.post("/api/v1/lab/audit", json=body).json()
    assert plain["split"] is None

    j = client.post("/api/v1/lab/audit", json={**body, "split": True}).json()
    assert j["matched"] == 3  # the top level is the whole window, unchanged
    sp = j["split"]
    assert (sp["dev_end"], sp["test_start"]) == ("2023-12-31", "2024-01-01")
    assert (sp["dev"]["matched"], sp["dev"]["taken"]["n"]) == (1, 1)
    assert sp["dev"]["trades"][0]["entry_date"] < "2024-01-01"
    assert (sp["test"]["matched"], sp["test"]["taken"]["n"]) == (2, 2)
    assert all(t["entry_date"] >= "2024-01-01" for t in sp["test"]["trades"])
    assert "split" not in sp["dev"] and "split" not in sp["test"]


def test_audit_split_respects_start_and_end(client: TestClient, across_split: None) -> None:
    body = {"rules": [{"detector_id": "pocket_pivot"}], "split": True}
    only_test = client.post("/api/v1/lab/audit", json={**body, "start": "2024-01-01"}).json()
    assert only_test["split"]["dev"] is None
    assert only_test["split"]["test"]["matched"] == 2
    only_dev = client.post("/api/v1/lab/audit", json={**body, "end": "2023-12-31"}).json()
    assert only_dev["split"]["test"] is None
    assert only_dev["split"]["dev"]["matched"] == 1
    mid = client.post(
        "/api/v1/lab/audit", json={**body, "start": "2023-12-20", "end": "2024-06-30"}
    ).json()
    assert mid["split"]["dev"]["matched"] == 1 and mid["split"]["test"]["matched"] == 1


def test_audit_benchmark_falls_back_to_exchange_index(
    client: TestClient, db_session: Session, stored: list[date]
) -> None:
    """#290: an LQ45-home scope has no LQ45 level series, so it benchmarks against JCI (JKSE)."""
    idx = db_session.execute(select(Index).where(Index.code == "JCI")).scalar_one()
    idx.code = "LQ45"
    ms = MacroSeries(code="JKSE", name="JCI", source="yahoo", source_symbol="^JKSE", unit="pts")
    db_session.add(ms)
    db_session.flush()
    for k, d in enumerate(stored):
        db_session.add(MacroObservation(series_id=ms.id, date=d, value=1000.0 + 10 * k))
    db_session.commit()
    for body in (
        {"rules": [{"detector_id": "pocket_pivot"}]},
        {"rules": [{"detector_id": "pocket_pivot"}], "index_code": "LQ45"},
    ):
        r = client.post("/api/v1/lab/audit", json=body)
        assert r.status_code == 200, r.text
        b = r.json()["benchmark"]
        assert b is not None and (b["index_code"], b["series"]) == ("LQ45", "JKSE")


@pytest.mark.parametrize(("symbol", "benchmarked"), [("SPY", True), ("TLT", False)])
def test_audit_no_equity_benchmark_for_a_rates_etf(
    client: TestClient, db_session: Session, stored: list[date], symbol: str, benchmarked: bool
) -> None:
    """#142 (Mirabel): a run holding a rates ETF has no S&P 500 benchmark; equity ETFs keep it."""
    idx = db_session.execute(select(Index).where(Index.code == "JCI")).scalar_one()
    idx.code, idx.exchange = "US_ETF", "US"
    for t in db_session.execute(select(Ticker)).scalars():
        t.exchange, t.asset_class = "US", "etf"
        if t.symbol == "AAAA":
            t.symbol = symbol
    ms = MacroSeries(code="SPX", name="S&P 500", source="yahoo", source_symbol="^GSPC", unit="pts")
    db_session.add(ms)
    db_session.flush()
    for k, d in enumerate(stored):
        db_session.add(MacroObservation(series_id=ms.id, date=d, value=1000.0 + 10 * k))
    db_session.commit()
    body = {"rules": [{"detector_id": "pocket_pivot"}], "max_positions": 1}
    j = client.post("/api/v1/lab/audit", json=body).json()
    assert symbol in {t["symbol"] for t in j["trades"]}
    if benchmarked:
        assert j["benchmark"] is not None and j["benchmark"]["series"] == "SPX"
    else:
        assert j["benchmark"] is None and j["portfolio"]["excess_total_return_pct"] is None
