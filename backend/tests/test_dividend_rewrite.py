"""Dividend price rewrite (#372)."""

from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.health.checks import run_data_checks
from app.models import (
    DailyPrice,
    PriceRescale,
    PriceRescaleReport,
    SignalEvent,
    SignalOutcome,
    SyncJob,
    SyncStatus,
    TechnicalIndicator,
    Ticker,
)
from app.rescale.__main__ import format_results, main
from app.rescale.core import MAX_STEP_BARS, Problem, dividend_factors, plan_daily, solve
from app.rescale.repair import Options, RepairError, run_repair, run_undo
from app.rescale.service import UndoError, clear_old_snapshots, early_signal_counts, record_report
from app.services.data_sync import DataSyncService
from app.sync.runner import run_job
from tests.test_price_corrections import _make_jci_ticker

TOL = {"overlap_tolerance_bps": 1.0, "factor_tolerance_bps": 1.0}


def weekdays(start: date, end: date) -> list[date]:
    out = []
    while start <= end:
        if start.weekday() < 5:
            out.append(start)
        start += timedelta(days=1)
    return out


DAYS = weekdays(date(2026, 10, 1), date(2026, 12, 18))
RAW = {d: 360.0 + 5.0 * math.sin(i / 3.0) + i * 0.1 for i, d in enumerate(DAYS)}


def day(month: int, number: int) -> date:
    return date(2026, month, number)


def adjusted(
    dividends: list[tuple[date, float]], asof: date, raw: dict[date, float] = RAW
) -> dict[date, float]:
    """What Yahoo shows on ``asof``: bars before each past ex-date scaled by its factor."""
    out = {d: c for d, c in raw.items() if d <= asof}
    for ex_date, amount in dividends:
        if ex_date > asof:
            continue
        factor = 1.0 - amount / raw[max(d for d in raw if d < ex_date)]
        out = {d: c * factor if d < ex_date else c for d, c in out.items()}
    return out


def frame(closes: dict[date, float], start: str = "2000-01-01") -> pd.DataFrame:
    days = [d for d in sorted(closes) if d >= date.fromisoformat(start[:10])]
    return pd.DataFrame(
        {
            "Date": days,
            "Open": [closes[d] * 0.99 for d in days],
            "High": [closes[d] * 1.01 for d in days],
            "Low": [closes[d] * 0.98 for d in days],
            "Close": [closes[d] for d in days],
            "Volume": [1000 for _ in days],
            "Adj Close": [closes[d] for d in days],
        }
    )


class Feed:
    """Picklable stand-in for Yahoo."""

    def __init__(self, closes, dividends=(), splits=()):
        self.closes = closes
        self.dividends = list(dividends)
        self.splits = list(splits)
        self.action_calls = 0

    def bars(self, symbol: str, start: str, end: str, suffix: str) -> pd.DataFrame:
        return frame(self.closes, start)

    def actions(self, symbol: str, suffix: str):
        self.action_calls += 1
        return [(d, "dividend", v) for d, v in self.dividends] + [
            (d, "split", 2.0) for d in self.splits
        ]


def at(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 22, 0, tzinfo=timezone.utc)


@pytest.fixture()
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    try:
        yield sessionmaker(engine)
    finally:
        engine.dispose()


@pytest.fixture()
def db(factory: sessionmaker[Session]) -> Iterator[Session]:
    with factory() as session:
        yield session


@pytest.fixture(autouse=True)
def switch_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_ENABLED", True)
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_MARKETS", ["IDX", "US"])
    monkeypatch.setattr(settings, "SYNC_COMPANY_INFO", False)


def sync(db: Session, ticker: Ticker, feed: Feed, on: date) -> None:
    DataSyncService(
        db, fetch_bars=feed.bars, fetch_actions_fn=feed.actions, now=lambda: at(on)
    ).sync_ticker(ticker)


def load(db: Session, symbol: str, closes: dict[date, float]) -> Ticker:
    """Store a history as the earlier syncs left it."""
    _, ticker = _make_jci_ticker(db, symbol)
    sync(db, ticker, Feed(closes), max(closes))
    return ticker


def closes_of(db: Session, ticker: Ticker) -> dict[date, float]:
    db.expire_all()
    rows = db.execute(
        select(DailyPrice.date, DailyPrice.close).where(DailyPrice.ticker_id == ticker.id)
    ).all()
    return dict(rows)


def assert_same(got: dict[date, float], want: dict[date, float]) -> None:
    assert got.keys() == want.keys()
    for d in want:
        assert got[d] == pytest.approx(want[d], rel=1e-9), d


def state(db: Session, ticker: Ticker) -> tuple:
    db.expire_all()
    prices = db.execute(
        select(
            DailyPrice.date,
            DailyPrice.open,
            DailyPrice.high,
            DailyPrice.low,
            DailyPrice.close,
            DailyPrice.volume,
            DailyPrice.adj_close,
        )
        .where(DailyPrice.ticker_id == ticker.id)
        .order_by(DailyPrice.date)
    ).all()
    indicators = db.execute(
        select(
            TechnicalIndicator.date,
            TechnicalIndicator.indicator_type,
            TechnicalIndicator.window_period,
            TechnicalIndicator.value,
        )
        .where(TechnicalIndicator.ticker_id == ticker.id)
        .order_by(
            TechnicalIndicator.indicator_type,
            TechnicalIndicator.window_period,
            TechnicalIndicator.date,
        )
    ).all()
    signals = db.execute(
        select(
            SignalEvent.id,
            SignalEvent.entry_price,
            SignalEvent.invalidation_level,
            SignalEvent.target_level,
            SignalEvent.geometry,
            SignalEvent.context,
        ).where(SignalEvent.ticker_id == ticker.id)
    ).all()
    outcomes = db.execute(
        select(
            SignalOutcome.event_id,
            SignalOutcome.horizon_bars,
            SignalOutcome.status,
            SignalOutcome.raw_return_pct,
            SignalOutcome.resolved_at,
        ).order_by(SignalOutcome.event_id, SignalOutcome.horizon_bars)
    ).all()
    return prices, indicators, signals, outcomes


def add_signal(db: Session, ticker: Ticker, on: date, entry: float, **extra) -> SignalEvent:
    event = SignalEvent(
        ticker_id=ticker.id,
        detector_id="test",
        detector_version="1",
        params_hash="x",
        dedup_key=on.isoformat(),
        signal_date=on,
        direction="bullish",
        sub_type="t",
        entry_price=entry,
        invalidation_level=entry * 0.9,
        target_level=entry * 1.1,
        geometry={"upper_line": {"start_price": entry, "slope_z": 2.0}},
        context={"atr": 4.0, "rsi_14": 55.0},
        **extra,
    )
    db.add(event)
    db.commit()
    return event


DIV = (day(12, 15), 1.99)
FACTOR = 1.0 - 1.99 / RAW[day(12, 14)]


def test_factor_comes_from_the_dividend_and_newer_factors() -> None:
    divs = [(day(12, 3), 4.0), DIV]
    factors = dividend_factors(adjusted(divs, day(12, 16)), divs)
    assert factors[DIV[0]][1] == pytest.approx(FACTOR, rel=1e-12)
    assert factors[day(12, 3)][1] == pytest.approx(1 - 4.0 / RAW[day(12, 2)], rel=1e-12)


def test_solve_leaves_bars_on_or_after_the_ex_date_out_of_the_check() -> None:
    """DPZ: the revision window reached past the ex-date; older bars are one step behind."""
    new = adjusted([DIV], day(12, 18))
    stored = {d: (new[d] if d >= day(12, 8) else RAW[d]) for d in new}
    plan = solve(stored, new, [DIV], **TOL)
    assert plan.problem is None
    [item] = plan.rescales
    assert (item.ex_date, item.step_date) == (day(12, 15), day(12, 8))
    assert item.factor == pytest.approx(FACTOR, rel=1e-12)


def test_solve_rejects_far_dividend_for_old_step() -> None:
    """An unrelated shift far before an ex-date must report disagree, not match by luck."""
    new = adjusted([DIV], day(12, 18))
    far_step = DAYS[DAYS.index(day(12, 15)) - MAX_STEP_BARS - 1]
    stored = {d: (new[d] / FACTOR if d < far_step else new[d]) for d in new}
    plan = solve(stored, new, [DIV], **TOL)
    assert plan.problem is not None and plan.problem.reason == "disagree"
    assert not plan.rescales

    # At exactly MAX_STEP_BARS common bars before the ex-date, it still matches.
    near_step = DAYS[DAYS.index(day(12, 15)) - MAX_STEP_BARS]
    stored_near = {d: (new[d] / FACTOR if d < near_step else new[d]) for d in new}
    ok = solve(stored_near, new, [DIV], **TOL)
    assert ok.problem is None and len(ok.rescales) == 1


def test_solve_combination_rejects_far_member() -> None:
    """Every member of a combined match must lie within MAX_STEP_BARS of the step."""
    far_div = (day(12, 15), 1.99)
    near_div = (day(11, 5), 3.0)
    new = adjusted([near_div, far_div], day(12, 18))
    factors = dividend_factors(new, [near_div, far_div])
    combined_factor = factors[near_div[0]][1] * factors[far_div[0]][1]
    stored = {d: (new[d] / combined_factor if d < near_div[0] else new[d]) for d in new}
    plan = solve(stored, new, [near_div, far_div], **TOL)
    assert plan.problem is not None and plan.problem.reason == "disagree"
    assert not plan.rescales

    # Two dividends within MAX_STEP_BARS of the step still match together.
    close_div = (day(11, 10), 1.99)
    new_close = adjusted([near_div, close_div], day(12, 18))
    close_factors = dividend_factors(new_close, [near_div, close_div])
    close_combined = close_factors[near_div[0]][1] * close_factors[close_div[0]][1]
    stored_close = {
        d: (new_close[d] / close_combined if d < near_div[0] else new_close[d]) for d in new_close
    }
    ok = solve(stored_close, new_close, [near_div, close_div], **TOL)
    assert ok.problem is None and {r.ex_date for r in ok.rescales} == {near_div[0], close_div[0]}


def test_split_is_reported_not_rewritten() -> None:
    old = {d: RAW[d] for d in DAYS[:20]}
    halved = {d: v / 2 for d, v in old.items()}
    plan = plan_daily(old, halved, [], [DAYS[19]], today=DAYS[19], logged=(), **TOL)
    assert plan.problem is not None and plan.problem.reason == "split"
    assert not plan.rescales


def test_one_revised_bar_is_not_a_problem() -> None:
    old = {d: RAW[d] for d in DAYS[:6]}
    new = {**old, DAYS[3]: old[DAYS[3]] * 1.02}
    plan = plan_daily(old, new, [], [], today=DAYS[5], logged=(), **TOL)
    assert plan.problem is None and not plan.rescales


def test_daily_sync_rewrites_history_once_and_undo_restores_it(
    db: Session, factory: sessionmaker[Session]
) -> None:
    before_ex = day(12, 14)
    ticker = load(db, "DPZ", adjusted([], before_ex))
    old_signal = add_signal(db, ticker, day(11, 2), RAW[day(11, 2)])
    window_signal = add_signal(db, ticker, day(12, 10), RAW[day(12, 10)])
    db.add_all(
        [
            # Ended long before the ex-date: its row must not change.
            SignalOutcome(
                event_id=old_signal.id,
                horizon_bars=5,
                status="hit",
                raw_return_pct=1.25,
                fee_bps=40.0,
                resolved_at=at(day(11, 10)),
            ),
            SignalOutcome(
                event_id=window_signal.id, horizon_bars=3, status="pending", fee_bps=40.0
            ),
        ]
    )
    db.commit()
    before = state(db, ticker)

    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])
    sync(db, ticker, feed, day(12, 16))

    assert_same(closes_of(db, ticker), feed.closes)
    volumes = set(db.scalars(select(DailyPrice.volume).where(DailyPrice.ticker_id == ticker.id)))
    assert volumes == {1000}
    db.expire_all()
    for event, entry in ((old_signal, RAW[day(11, 2)]), (window_signal, RAW[day(12, 10)])):
        row = db.get(SignalEvent, event.id)
        assert row.entry_price == pytest.approx(entry * FACTOR)
        assert row.invalidation_level == pytest.approx(entry * 0.9 * FACTOR)
        assert row.target_level == pytest.approx(entry * 1.1 * FACTOR)
        assert row.geometry["upper_line"]["start_price"] == pytest.approx(entry * FACTOR)
        assert row.geometry["upper_line"]["slope_z"] == 2.0
        assert row.context == {"atr": pytest.approx(4.0 * FACTOR), "rsi_14": 55.0}
        assert row.dedup_key == event.signal_date.isoformat()
    kept = db.get(SignalOutcome, (old_signal.id, 5))
    assert (kept.status, kept.raw_return_pct) == ("hit", 1.25)
    regraded = db.get(SignalOutcome, (window_signal.id, 3))
    closes = closes_of(db, ticker)
    entry = RAW[day(12, 10)] * FACTOR
    assert regraded.status != "pending"
    assert regraded.raw_return_pct == pytest.approx((closes[day(12, 15)] / entry - 1) * 100)
    [log] = db.scalars(select(PriceRescale)).all()
    assert (log.ex_date, log.source, log.first_date) == (DIV[0], "sync", DAYS[0])
    assert log.signal_count == 2 and log.outcome_count == 1
    sma = db.scalar(
        select(TechnicalIndicator.value).where(
            TechnicalIndicator.ticker_id == ticker.id,
            TechnicalIndicator.indicator_type == "sma",
            TechnicalIndicator.window_period == 20,
            TechnicalIndicator.date == day(11, 2),
        )
    )
    want = sorted(d for d in closes if d <= day(11, 2))[-20:]
    assert sma == pytest.approx(sum(closes[d] for d in want) / 20)

    # Rerun: same feed, same day.
    after = state(db, ticker)
    sync(db, ticker, feed, day(12, 16))
    assert state(db, ticker) == after
    assert len(db.scalars(select(PriceRescale)).all()) == 1

    run_undo(factory, log.id)
    restored = state(db, ticker)
    # The undo reverses the rewrite; bars first stored by that sync stay.
    assert restored[0][: len(before[0])] == before[0]
    assert restored[2:] == before[2:]
    with pytest.raises(Exception, match="already undone"):
        run_undo(factory, log.id)
    # The daily sync does not apply an undone dividend again.
    sync(db, ticker, feed, day(12, 16))
    assert len(db.scalars(select(PriceRescale)).all()) == 1


def test_switch_off_changes_nothing_extra(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_ENABLED", False)
    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])
    sync(db, ticker, feed, day(12, 16))
    closes = closes_of(db, ticker)
    assert closes[DAYS[0]] == RAW[DAYS[0]]
    assert closes[day(12, 14)] == pytest.approx(feed.closes[day(12, 14)])
    assert feed.action_calls == 0
    assert not db.scalars(select(PriceRescale)).all()
    assert not db.scalars(select(PriceRescaleReport)).all()


def test_late_sync_still_rewrites(db: Session) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 11)))
    feed = Feed(adjusted([DIV], day(12, 18)), [DIV])
    sync(db, ticker, feed, day(12, 18))  # ex-date bar was never synced on its day
    assert_same(closes_of(db, ticker), feed.closes)
    assert len(db.scalars(select(PriceRescale)).all()) == 1


def test_two_dividends_in_one_window(db: Session, factory: sessionmaker[Session]) -> None:
    divs = [(day(12, 10), 3.0), DIV]
    ticker = load(db, "DPZ", adjusted([], day(12, 9)))
    before = state(db, ticker)
    feed = Feed(adjusted(divs, day(12, 16)), divs)
    sync(db, ticker, feed, day(12, 16))
    # Neither dividend had been applied to any stored bar.
    assert_same(closes_of(db, ticker), feed.closes)
    logs = db.scalars(select(PriceRescale).order_by(PriceRescale.id)).all()
    assert [row.ex_date for row in logs] == [day(12, 15), day(12, 10)]
    with pytest.raises(Exception, match="later log rows first"):
        run_undo(factory, logs[0].id)

    # Undoing the newer row leaves all bars before 12-10 on one scale (the 12-15 factor).
    run_undo(factory, logs[1].id)
    partial = closes_of(db, ticker)
    ratios = {round(partial[d] / RAW[d], 8) for d in partial if d < day(12, 10)}
    assert len(ratios) == 1
    assert next(iter(ratios)) == pytest.approx(FACTOR, rel=1e-7)

    # Undoing the remaining row restores every bar to the initial scale (1.0).
    run_undo(factory, logs[0].id)
    assert state(db, ticker)[0][: len(before[0])] == before[0]


def test_sync_clears_only_applied_report_while_repair_clears_all(
    db: Session, factory: sessionmaker[Session]
) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    record_report(db, ticker.id, Problem("disagree", day(11, 3), "older step, not repaired"))
    record_report(db, ticker.id, Problem("over_limit", DIV[0], "deferred earlier"))
    db.commit()

    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])
    sync(db, ticker, feed, day(12, 16))
    remaining = db.scalars(select(PriceRescaleReport)).all()
    assert [(r.ex_date, r.reason) for r in remaining] == [(day(11, 3), "disagree")]

    # Full-history repair sees no remaining discrepancy and clears the older report.
    [result] = run_repair(
        factory,
        workers=1,
        options=Options(write=True),
        fetch_bars=Feed(adjusted([DIV], day(12, 18)), [DIV]).bars,
        actions=feed.actions,
        now=lambda: at(day(12, 18)),
    )
    assert result.problem is None
    assert not db.scalars(select(PriceRescaleReport)).all()


def test_disagreement_changes_no_older_bar_and_reports(db: Session) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    wrong = Feed(adjusted([DIV], day(12, 16)), [(DIV[0], 9.0)])
    sync(db, ticker, wrong, day(12, 16))
    assert closes_of(db, ticker)[DAYS[0]] == RAW[DAYS[0]]
    assert not db.scalars(select(PriceRescale)).all()
    [report] = db.scalars(select(PriceRescaleReport)).all()
    assert (report.reason, report.ex_date) == ("disagree", DIV[0])
    checks = {c["id"]: c for c in run_data_checks(db, now=at(day(12, 16)))["checks"]}
    assert checks["dividend_rewrites"]["status"] == "warn"
    assert checks["dividend_rewrites"]["sample_tickers"] == ["DPZ"]
    assert checks["dividend_rewrites"]["detail"] == "DPZ: disagree at 2026-12-15"


def test_shift_without_a_dividend_is_reported(db: Session) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    sync(db, ticker, Feed(adjusted([DIV], day(12, 16))), day(12, 16))
    [report] = db.scalars(select(PriceRescaleReport)).all()
    assert report.reason == "no_dividend"


def test_repair_finds_an_unlogged_step_and_dry_run_stores_nothing(
    db: Session, factory: sessionmaker[Session]
) -> None:
    new = adjusted([DIV], day(12, 18))
    stored = {d: (new[d] if d >= day(12, 8) else RAW[d]) for d in new}
    ticker = load(db, "DPZ", stored)
    add_signal(db, ticker, day(11, 2), RAW[day(11, 2)])
    # A signal on a bar that was already revised, computed after the revision, stays.
    fresh = add_signal(db, ticker, day(12, 10), new[day(12, 10)])
    before = state(db, ticker)
    feed = Feed(new, [DIV])
    args = {"fetch_bars": feed.bars, "actions": feed.actions, "now": lambda: at(day(12, 18))}

    [dry] = run_repair(factory, workers=1, **args)
    assert (dry.rescales, dry.signals, dry.problem) == (1, 1, None)
    assert state(db, ticker) == before
    assert not db.scalars(select(PriceRescale)).all()
    assert "DRY RUN" in format_results([dry], write=False)

    with pytest.raises(RepairError, match="over the limit"):
        run_repair(factory, workers=1, options=Options(write=True), max_tickers=0, **args)
    assert state(db, ticker) == before

    [done] = run_repair(
        factory, workers=1, options=Options(write=True, compare_signals=True), **args
    )
    assert done.rescales == 1 and done.bars == dry.bars
    assert_same(closes_of(db, ticker), new)
    db.expire_all()
    assert db.get(SignalEvent, fresh.id).entry_price == new[day(12, 10)]
    [log] = db.scalars(select(PriceRescale)).all()
    assert (log.source, log.step_date) == ("repair", day(12, 8))

    [again] = run_repair(factory, workers=1, options=Options(write=True), **args)
    assert again.rescales == 0 and again.problem is None

    run_undo(factory, log.id)
    assert state(db, ticker) == before
    [skipped] = run_repair(factory, workers=1, **args)
    assert skipped.rescales == 0 and skipped.problem is not None
    [redo] = run_repair(factory, workers=1, options=Options(include_undone=True), **args)
    assert redo.rescales == 1


def test_repair_uses_worker_processes(db: Session, factory: sessionmaker[Session]) -> None:
    feed = Feed(adjusted([DIV], day(12, 18)), [DIV])
    for symbol in ("AAA", "BBB"):
        load(db, symbol, adjusted([], day(12, 14)))
    results = run_repair(
        factory,
        workers=2,
        options=Options(write=True),
        fetch_bars=feed.bars,
        actions=feed.actions,
        now=lambda: at(day(12, 18)),
    )
    assert [(r.symbol, r.rescales, r.problem) for r in results] == [
        ("AAA", 1, None),
        ("BBB", 1, None),
    ]
    assert len(db.scalars(select(PriceRescale)).all()) == 2


@pytest.mark.parametrize("limit, rewritten", [(1, 0), (2, 2)])
def test_sync_job_ticker_limit(
    db: Session,
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    limit: int,
    rewritten: int,
) -> None:
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_MAX_TICKERS_IDX", limit)
    for symbol in ("AAA", "BBB"):
        load(db, symbol, adjusted([], day(12, 14)))
    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])

    def service(session: Session) -> DataSyncService:
        return DataSyncService(
            session,
            fetch_bars=feed.bars,
            fetch_actions_fn=feed.actions,
            now=lambda: at(day(12, 16)),
        )

    outcome = run_job(
        factory,
        index_code="JCI",
        skip_ticker_list=True,
        service_factory=service,
        batch_size=1,
    )
    assert (outcome.processed, outcome.failed, outcome.status) == (2, 0, "completed")
    db.expire_all()
    assert len(db.scalars(select(PriceRescale)).all()) == rewritten
    reports = db.execute(select(PriceRescaleReport.reason, PriceRescaleReport.detail)).all()
    assert reports == [("over_limit", "more than 1 IDX tickers in one run")] * (2 - rewritten)


def _run_mixed_job(
    db: Session, factory: sessionmaker[Session], markets: dict[str, tuple[str, str]]
) -> tuple[set[str], set[str]]:
    """One job over tickers of several markets; (rewritten, reported) symbols."""
    for symbol, (exchange, asset_class) in markets.items():
        ticker = load(db, symbol, adjusted([], day(12, 14)))
        ticker.exchange, ticker.asset_class = exchange, asset_class
        db.commit()
    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])

    def service(session: Session) -> DataSyncService:
        return DataSyncService(
            session,
            fetch_bars=feed.bars,
            fetch_actions_fn=feed.actions,
            now=lambda: at(day(12, 16)),
        )

    outcome = run_job(
        factory, index_code="JCI", skip_ticker_list=True, service_factory=service, batch_size=1
    )
    assert (outcome.processed, outcome.failed, outcome.status) == (len(markets), 0, "completed")
    db.expire_all()

    def symbols(model) -> set[str]:
        return set(db.scalars(select(Ticker.symbol).join(model, model.ticker_id == Ticker.id)))

    return symbols(PriceRescale), symbols(PriceRescaleReport)


MIXED = {
    "AAA": ("IDX", "equity"),
    "BBB": ("NASDAQ", "equity"),
    "CCC": ("NYSEARCA", "etf"),
    "DDD": ("SGX", "equity"),
}


def test_only_the_market_over_its_limit_is_held(
    db: Session, factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """US stocks and ETFs count together; IDX is still rewritten; SGX is not listed."""
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_MAX_TICKERS_IDX", 1)
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_MAX_TICKERS_US", 1)
    rewritten, reported = _run_mixed_job(db, factory, MIXED)
    assert (rewritten, reported) == ({"AAA"}, {"BBB", "CCC"})
    for symbol in ("BBB", "CCC", "DDD"):
        ticker = db.scalars(select(Ticker).where(Ticker.symbol == symbol)).one()
        assert closes_of(db, ticker)[DAYS[0]] == RAW[DAYS[0]]
    details = set(db.scalars(select(PriceRescaleReport.detail)))
    assert details == {"more than 1 US tickers in one run"}


@pytest.mark.parametrize("markets, want", [([], set()), (["US"], {"BBB", "CCC"})])
def test_a_market_not_listed_is_never_rewritten(
    db: Session,
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    markets: list[str],
    want: set[str],
) -> None:
    monkeypatch.setattr(settings, "DIVIDEND_REWRITE_MARKETS", markets)
    assert _run_mixed_job(db, factory, MIXED) == (want, set())


def _early_signal_setup(db: Session) -> tuple[Ticker, dict[str, SignalEvent]]:
    """US timing: the ex-date bar is stored and scanned while the older bars are still raw."""
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    ticker.exchange = "NYSE"
    db.commit()
    events = {"before": add_signal(db, ticker, day(12, 1), RAW[day(12, 1)])}
    ex_date = DIV[0]
    sync(db, ticker, Feed({d: c for d, c in RAW.items() if d <= ex_date}, [DIV]), ex_date)
    assert not db.scalars(select(PriceRescale)).all()
    close = RAW[ex_date]
    old_low, new_low = RAW[day(12, 9)] * 0.98, close * 0.98

    def early(detector: str, on: date, **levels) -> SignalEvent:
        event = SignalEvent(
            ticker_id=ticker.id,
            detector_id=detector,
            detector_version="1.0.0",
            params_hash="x",
            dedup_key=on.isoformat(),
            signal_date=on,
            direction="bullish",
            sub_type="t",
            entry_price=RAW[on],
            **{"target_level": None, "geometry": {}, "context": {}, **levels},
        )
        db.add(event)
        db.commit()
        return event

    events["old_low"] = early(
        "divergence",
        ex_date,
        invalidation_level=old_low,
        geometry={"p1": {"price": old_low, "rsi": 30.0}, "p2": {"price": new_low}},
    )
    events["new_low"] = early("rs_breakout", ex_date, invalidation_level=new_low)
    events["atr_stop"] = early(
        "mean_reversion",
        ex_date,
        invalidation_level=close - 6.0,
        target_level=350.0,
        context={"z": -2.1, "atr": 4.0},
    )
    events["triangle"] = early(
        "triangle", ex_date, invalidation_level=340.0, target_level=close + 20.0
    )
    events["rescanned"] = early("triangle", day(12, 8), invalidation_level=340.0)
    db.add(
        SignalOutcome(event_id=events["old_low"].id, horizon_bars=5, status="pending", fee_bps=70.0)
    )
    db.commit()
    return ticker, events


def test_signals_scanned_before_the_rescale_are_found_and_scaled(
    db: Session,
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ticker, events = _early_signal_setup(db)
    before = state(db, ticker)
    ids = {name: event.id for name, event in events.items()}
    created = {e.id: e.created_at for e in events.values()}
    close, old_low = RAW[DIV[0]], RAW[day(12, 9)] * 0.98

    sync(db, ticker, Feed(adjusted([DIV], day(12, 16)), [DIV]), day(12, 16))
    # Found by a scan after the rewrite: not one of them.
    late = add_signal(db, ticker, day(12, 16), RAW[day(12, 16)])
    db.expire_all()
    row = {name: db.get(SignalEvent, i) for name, i in ids.items()}
    assert {e.id: e.created_at for e in row.values()} == created

    for name in ("old_low", "new_low", "atr_stop", "triangle"):
        assert row[name].entry_price == close  # the ex-date bar itself is not rescaled
    assert row["old_low"].invalidation_level == pytest.approx(old_low * FACTOR)
    assert row["old_low"].geometry["p1"] == {"price": pytest.approx(old_low * FACTOR), "rsi": 30.0}
    assert row["old_low"].geometry["p2"]["price"] == close * 0.98
    assert row["new_low"].invalidation_level == close * 0.98
    assert row["atr_stop"].invalidation_level == pytest.approx(close - 6.0 * FACTOR)
    assert row["atr_stop"].target_level == pytest.approx(350.0 * FACTOR)
    assert row["atr_stop"].context == {"z": -2.1, "atr": pytest.approx(4.0 * FACTOR)}
    assert row["triangle"].invalidation_level == pytest.approx(340.0 * FACTOR)
    assert row["triangle"].target_level == pytest.approx(close + 20.0 * FACTOR)
    assert row["rescanned"].entry_price == pytest.approx(RAW[day(12, 8)] * FACTOR)
    assert row["before"].entry_price == pytest.approx(RAW[day(12, 1)] * FACTOR)
    assert db.get(SignalEvent, late.id).entry_price == RAW[day(12, 16)]

    want = [
        ("US_EQ", "divergence", 1),
        ("US_EQ", "mean_reversion", 1),
        ("US_EQ", "rs_breakout", 1),
        ("US_EQ", "triangle", 2),
    ]
    assert early_signal_counts(db) == want == early_signal_counts(db, "JCI")
    monkeypatch.setattr("app.db.database.SessionLocal", factory)
    assert main(["early-signals"]) == 0
    out = capsys.readouterr().out
    assert "US_EQ triangle 2" in out and "total: 5" in out
    assert main(["early-signals", "--index", "NOPE"]) == 1

    db.delete(db.get(SignalEvent, late.id))
    db.commit()
    run_undo(factory, db.scalars(select(PriceRescale.id)).one())
    assert state(db, ticker)[2:] == before[2:]
    assert early_signal_counts(db) == []


def test_no_early_signals_when_one_sync_stores_and_rescales(db: Session) -> None:
    """IDX timing: the scan never sees the ex-date bar next to old-scale bars."""
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    add_signal(db, ticker, day(12, 10), RAW[day(12, 10)])
    sync(db, ticker, Feed(adjusted([DIV], DIV[0]), [DIV]), DIV[0])
    event = add_signal(db, ticker, DIV[0], RAW[DIV[0]])
    sync(db, ticker, Feed(adjusted([DIV], day(12, 16)), [DIV]), day(12, 16))
    assert len(db.scalars(select(PriceRescale)).all()) == 1
    assert early_signal_counts(db) == []
    db.expire_all()
    assert db.get(SignalEvent, event.id).entry_price == RAW[DIV[0]]


@pytest.mark.parametrize(
    "symbol, cutoff, ratio",
    [("FISH", date(2025, 9, 1), 10.0), ("PPGL", date(2026, 10, 26), 5.0 / 3.0)],
)
def test_rewrite_works_with_price_corrections(
    db: Session, factory: sessionmaker[Session], symbol: str, cutoff: date, ratio: float
) -> None:
    """The source still shows the unsplit prices before the cutoff (#249, #350)."""
    days = weekdays(cutoff - timedelta(days=30), date(2026, 12, 18))
    raw = {d: 100.0 + (i % 7) for i, d in enumerate(days)}
    divs = [(day(12, 15), 2.0)]

    def source(closes: dict[date, float]) -> dict[date, float]:
        return {d: c * ratio if d < cutoff else c for d, c in closes.items()}

    ticker = load(db, symbol, source(adjusted([], day(12, 14), raw)))
    assert_same(closes_of(db, ticker), adjusted([], day(12, 14), raw))
    feed = Feed(source(adjusted(divs, day(12, 16), raw)), divs)
    sync(db, ticker, feed, day(12, 16))
    assert_same(closes_of(db, ticker), adjusted(divs, day(12, 16), raw))
    [log] = db.scalars(select(PriceRescale)).all()

    run_undo(factory, log.id)
    # The repair compares the whole corrected history and applies the same factor.
    [result] = run_repair(
        factory,
        workers=1,
        options=Options(write=True, include_undone=True),
        fetch_bars=feed.bars,
        actions=feed.actions,
        now=lambda: at(day(12, 16)),
    )
    assert result.problem is None
    assert_same(closes_of(db, ticker), adjusted(divs, day(12, 16), raw))


def test_scan_comparison_counts_signals_per_detector(
    db: Session, factory: sessionmaker[Session]
) -> None:
    from app.detectors import list_detectors

    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    detector = list_detectors()[0]
    add_signal(db, ticker, day(11, 2), RAW[day(11, 2)])
    event = db.scalars(select(SignalEvent)).one()
    event.detector_id = detector.id
    event.detector_version = detector.version
    event.params_hash = detector.params_hash()
    db.commit()
    feed = Feed(adjusted([DIV], day(12, 18)), [DIV])
    [result] = run_repair(
        factory,
        workers=1,
        options=Options(compare_signals=True),
        fetch_bars=feed.bars,
        actions=feed.actions,
        now=lambda: at(day(12, 18)),
    )
    assert result.scan_diff[detector.id][0] == 1  # no scan produces that stored key
    assert f"full scan {detector.id}: remove 1" in format_results([result], write=False)


def test_cli_log_and_undo(
    db: Session,
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])
    sync(db, ticker, feed, day(12, 16))
    log_id = db.scalars(select(PriceRescale.id)).one()
    monkeypatch.setattr("app.db.database.SessionLocal", factory)

    assert main(["log", "--index", "JCI"]) == 0
    assert f"{log_id} DPZ 2026-12-15" in capsys.readouterr().out
    assert main(["undo", str(log_id)]) == 0
    assert main(["undo", str(log_id)]) == 1
    assert "already undone" in capsys.readouterr().err
    assert main(["log", "--index", "NOPE"]) == 1


def test_old_snapshot_is_cleared_and_the_row_stays(
    db: Session,
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ticker = load(db, "DPZ", adjusted([], day(12, 14)))
    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])
    sync(db, ticker, feed, day(12, 16))
    log = db.scalars(select(PriceRescale)).one()
    after = state(db, ticker)
    monkeypatch.setattr("app.db.database.SessionLocal", factory)
    keep = timedelta(days=settings.DIVIDEND_SNAPSHOT_RETENTION_DAYS)

    assert clear_old_snapshots(db, now=log.applied_at + keep) == 0
    assert main(["log", "--index", "JCI"]) == 0
    head, row = capsys.readouterr().out.strip().splitlines()
    assert (head.split()[-1], row.split()[-2:]) == ("can_undo", ["no", "yes"])

    assert clear_old_snapshots(db, now=log.applied_at + keep + timedelta(seconds=1)) == 1
    assert clear_old_snapshots(db, now=log.applied_at + 2 * keep) == 0
    db.expire_all()
    log = db.scalars(select(PriceRescale)).one()
    assert (log.snapshot, log.undone_at) == ({}, None)
    assert main(["log", "--index", "JCI"]) == 0
    assert capsys.readouterr().out.split()[-2:] == ["no", "no"]

    with pytest.raises(UndoError, match="cleared after 90 days"):
        run_undo(factory, log.id)
    assert main(["undo", str(log.id)]) == 1
    assert "can no longer be undone" in capsys.readouterr().err
    db.expire_all()
    assert state(db, ticker) == after
    assert db.scalars(select(PriceRescale.undone_at)).one() is None

    # The log row still stops the same dividend from being applied again.
    sync(db, ticker, feed, day(12, 16))
    assert state(db, ticker) == after
    assert db.scalars(select(PriceRescale.id)).all() == [log.id]


def test_repair_with_rescales_clears_older_reports(
    db: Session, factory: sessionmaker[Session]
) -> None:
    new = adjusted([DIV], day(12, 18))
    stored = {d: (new[d] if d >= day(12, 8) else RAW[d]) for d in new}
    ticker = load(db, "DPZ", stored)
    record_report(db, ticker.id, Problem("disagree", day(11, 3), "resolved elsewhere"))
    db.commit()
    feed = Feed(new, [DIV])
    [result] = run_repair(
        factory,
        workers=1,
        options=Options(write=True),
        fetch_bars=feed.bars,
        actions=feed.actions,
        now=lambda: at(day(12, 18)),
    )
    assert result.rescales == 1 and result.problem is None
    assert not db.scalars(select(PriceRescaleReport)).all()


def test_cancelled_job_before_second_pass_resets_sync_status(
    db: Session, factory: sessionmaker[Session]
) -> None:
    ticker = load(db, "AAA", adjusted([], day(12, 14)))
    feed = Feed(adjusted([DIV], day(12, 16)), [DIV])
    cancel_once = True

    def fetch_and_cancel(symbol: str, start: str, end: str, suffix: str) -> pd.DataFrame:
        nonlocal cancel_once
        if cancel_once:
            cancel_once = False
            with factory() as other:
                job = other.scalars(select(SyncJob)).one()
                job.status = "cancelled"
                other.commit()
        return feed.bars(symbol, start, end, suffix)

    def service(session: Session) -> DataSyncService:
        return DataSyncService(
            session,
            fetch_bars=fetch_and_cancel,
            fetch_actions_fn=feed.actions,
            now=lambda: at(day(12, 16)),
        )

    outcome = run_job(
        factory,
        index_code="JCI",
        skip_ticker_list=True,
        service_factory=service,
        batch_size=1,
    )
    assert outcome.status == "cancelled"
    db.expire_all()
    status = db.scalar(select(SyncStatus).where(SyncStatus.ticker_id == ticker.id))
    assert status is not None and status.status == "completed"
    assert not db.scalars(select(PriceRescale)).all()

    recovered = run_job(
        factory,
        index_code="JCI",
        skip_ticker_list=True,
        service_factory=service,
        batch_size=1,
    )
    assert (recovered.status, recovered.processed, recovered.failed) == ("completed", 1, 0)
    assert len(db.scalars(select(PriceRescale)).all()) == 1
