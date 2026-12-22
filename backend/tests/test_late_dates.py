"""Late-dated signal correction (#371)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.evaluation.synthetic import generate_synthetic_dataset
from app.models import (
    DailyPrice,
    Index,
    PriceRescale,
    SignalEvent,
    SignalLateDateFix,
    SignalOutcome,
    TechnicalIndicator,
    Ticker,
)
from app.signals.__main__ import main
from app.signals.late_date_restore import RestoreError, restore_late_dates
from app.signals.late_dates import ApprovedListError, fix_late_dates, read_approved_ids
from app.signals.pipeline import backfill_signals


@pytest.fixture()
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        index = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
        db.add(index)
        db.flush()
        for symbol, bars in generate_synthetic_dataset(num_tickers=3, seed=42).items():
            ticker = Ticker(symbol=symbol, name=symbol, index_id=index.id, is_active=True)
            db.add(ticker)
            db.flush()
            for b in bars:
                db.add(
                    DailyPrice(
                        ticker_id=ticker.id,
                        date=b.date,
                        open=b.close,
                        high=b.high,
                        low=b.low,
                        close=b.close,
                        volume=int(b.volume) if b.volume is not None else 100_000,
                    )
                )
                if b.rsi is not None:
                    db.add(
                        TechnicalIndicator(
                            ticker_id=ticker.id,
                            date=b.date,
                            indicator_type="rsi",
                            window_period=14,
                            value=b.rsi,
                        )
                    )
        db.commit()
    backfill_signals(factory, index_code="JCI", n_bootstrap=50, seed=42)
    try:
        yield factory
    finally:
        engine.dispose()


def _rows(db: Session, model: Any, skip: tuple[str, ...] = ()) -> dict[Any, tuple[Any, ...]]:
    columns = [c.name for c in model.__table__.columns if c.name not in skip]
    return {
        tuple(getattr(r, k.name) for k in model.__table__.primary_key): tuple(
            getattr(r, c) for c in columns
        )
        for r in db.scalars(select(model)).all()
    }


def _snapshot(factory: sessionmaker[Session]) -> tuple[dict, dict]:
    with factory() as db:
        return _rows(db, SignalEvent), _rows(db, SignalOutcome, skip=("resolved_at",))


def _event(db: Session, *, recent: bool) -> SignalEvent:
    """A divergence or triangle event with more (or at most) 20 bars after its date."""
    events = db.scalars(
        select(SignalEvent)
        .where(SignalEvent.detector_id.in_(("divergence", "triangle")))
        .order_by(SignalEvent.signal_date.desc(), SignalEvent.id)
    ).all()
    for event in events:
        last = db.scalars(
            select(DailyPrice.date)
            .where(DailyPrice.ticker_id == event.ticker_id)
            .order_by(DailyPrice.date.desc())
            .limit(30)
        ).all()
        if (event.signal_date >= last[20]) is recent:
            return event
    raise AssertionError("no suitable event in the synthetic data")


def _make_late(factory: sessionmaker[Session], *, recent: bool = False) -> int:
    with factory() as db:
        event = _event(db, recent=recent)
        event.signal_date += timedelta(days=1 if recent else 3)
        event.entry_price = float(event.entry_price) + 1
        for outcome in db.scalars(select(SignalOutcome).where(SignalOutcome.event_id == event.id)):
            outcome.raw_return_pct = 123.0
        db.commit()
        return event.id


@pytest.mark.parametrize("workers", [1, 2])
def test_dry_run_writes_nothing_then_write_restores_and_reruns_clean(
    factory: sessionmaker[Session], workers: int
) -> None:
    original = _snapshot(factory)
    event_id = _make_late(factory)
    late = _snapshot(factory)

    dry = fix_late_dates(factory, workers=workers)
    assert (dry.late_found, dry.eligible_count, dry.events_updated) == (1, 1, 0)
    assert dry.candidates[0].event_id == event_id
    assert _snapshot(factory) == late

    done = fix_late_dates(factory, write=True, approved_ids={event_id}, workers=workers)
    assert (done.events_updated, done.outcomes_updated, done.outcomes_inserted) == (1, 4, 0)
    assert _snapshot(factory) == original

    again = fix_late_dates(factory, write=True, approved_ids={event_id}, workers=workers)
    assert (again.late_found, again.events_updated) == (0, 0)
    assert _snapshot(factory) == original


def test_one_young_idx_row_blocks_every_idx_row(factory: sessionmaker[Session]) -> None:
    ids = {_make_late(factory), _make_late(factory, recent=True)}
    late = _snapshot(factory)

    summary = fix_late_dates(factory, write=True, approved_ids=ids, workers=1)

    assert summary.idx_blocked
    assert (summary.idx_late_count, summary.eligible_count, summary.events_updated) == (2, 0, 0)
    assert _snapshot(factory) == late


def test_blocked_idx_does_not_hold_a_us_row(factory: sessionmaker[Session]) -> None:
    idx_id = _make_late(factory, recent=True)
    with factory() as db:
        us = db.scalars(
            select(SignalEvent)
            .where(
                SignalEvent.detector_id.in_(("divergence", "triangle")),
                SignalEvent.ticker_id != db.get(SignalEvent, idx_id).ticker_id,
            )
            .order_by(SignalEvent.signal_date, SignalEvent.id)
        ).first()
        us_id, right_date = us.id, us.signal_date
        db.get(Ticker, us.ticker_id).exchange = "NASDAQ"
        us.signal_date += timedelta(days=3)
        db.commit()
    late = _snapshot(factory)

    summary = fix_late_dates(factory, write=True, approved_ids={idx_id, us_id}, workers=1)

    assert (summary.idx_blocked, summary.idx_late_count) == (True, 1)
    assert (summary.late_found, summary.eligible_count, summary.events_updated) == (2, 1, 1)
    events, outcomes = _snapshot(factory)
    assert {k for k in events if events[k] != late[0][k]} == {(us_id,)}
    assert {k[0] for k in outcomes if outcomes[k] != late[1][k]} <= {us_id}
    with factory() as db:
        assert db.get(SignalEvent, us_id).signal_date == right_date
        [fix] = db.scalars(select(SignalLateDateFix)).all()
        assert (fix.event_id, fix.market) == (us_id, "US_EQ")


def test_narrowed_run_never_writes_idx(factory: sessionmaker[Session]) -> None:
    event_id = _make_late(factory)
    with factory() as db:
        symbol = db.scalar(
            select(Ticker.symbol)
            .join(SignalEvent, SignalEvent.ticker_id == Ticker.id)
            .where(SignalEvent.id == event_id)
        )
    late = _snapshot(factory)

    summary = fix_late_dates(
        factory, symbols=[symbol], write=True, approved_ids={event_id}, workers=1
    )

    assert (summary.idx_late_count, summary.idx_blocked, summary.events_updated) == (1, True, 0)
    assert _snapshot(factory) == late


def _digests(factory: sessionmaker[Session]) -> dict[str, tuple[int, int]]:
    """Row checksums as text, so -0 and 0 differ."""
    with factory() as db:
        return {
            table: tuple(
                db.execute(
                    text(f"SELECT count(*), sum(hashtextextended(t::text, 0)) FROM {table} t")
                ).one()
            )
            for table in ("signal_events", "signal_outcomes")
        }


def test_write_is_logged_and_restore_gives_equal_checksums(
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    event_id = _make_late(factory)
    with factory() as db:
        event = db.get(SignalEvent, event_id)
        event.liquidity_tier, event.mcap_tier = "low", "high"
        old_date = event.signal_date
        rows = db.scalars(
            select(SignalOutcome)
            .where(SignalOutcome.event_id == event_id)
            .order_by(SignalOutcome.horizon_bars)
        ).all()
        rows[0].raw_return_pct = -0.0  # a zero move of a bearish signal
        db.delete(rows[-1])  # the write inserts this horizon; the restore takes it away
        db.commit()
    before = _digests(factory)
    with factory() as db:
        texts = db.scalars(text("SELECT raw_return_pct::text FROM signal_outcomes")).all()
    assert "-0" in texts

    done = fix_late_dates(factory, write=True, approved_ids={event_id}, workers=1)
    assert (done.events_updated, done.outcomes_inserted, done.run_id) == (1, 1, 1)
    written = _digests(factory)
    assert written != before
    with factory() as db:
        [fix] = db.scalars(select(SignalLateDateFix)).all()
        event = db.get(SignalEvent, event_id)
        assert (fix.event_id, fix.old_date, fix.new_date) == (
            event_id,
            old_date,
            event.signal_date,
        )
        assert (fix.market, fix.detector_id, fix.restored_at) == ("IDX", event.detector_id, None)
        assert fix.symbol == db.get(Ticker, event.ticker_id).symbol

    monkeypatch.setattr("app.db.database.SessionLocal", factory)
    assert main(["restore-late-dates"]) == 0
    assert "(DRY RUN) run=1" in capsys.readouterr().out
    assert _digests(factory) == written

    assert main(["restore-late-dates", "--run", "1", "--write"]) == 0
    assert "events_restored=1 by_market=IDX:1" in capsys.readouterr().out
    assert _digests(factory) == before
    with factory() as db:
        assert db.scalars(select(SignalLateDateFix.restored_at)).one() is not None
    assert main(["restore-late-dates"]) == 1
    assert "refused" in capsys.readouterr().err

    # The correction can be written again after a restore, as a new run.
    again = fix_late_dates(factory, write=True, approved_ids={event_id}, workers=1)
    assert (again.events_updated, again.run_id) == (1, 2)


def test_dry_run_and_failed_write_log_nothing(
    factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    event_id = _make_late(factory)
    before = _digests(factory)
    assert fix_late_dates(factory, workers=1).run_id is None

    def fail(*args: Any) -> None:
        raise RuntimeError("stop before the commit")

    monkeypatch.setattr("app.signals.late_dates._refresh_event_tiers", fail)
    with pytest.raises(RuntimeError, match="stop before"):
        fix_late_dates(factory, write=True, approved_ids={event_id}, workers=1)
    assert _digests(factory) == before
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(SignalLateDateFix)) == 0
    with pytest.raises(RestoreError, match="no correction"):
        restore_late_dates(factory)


def test_restore_grades_an_outcome_that_was_pending(factory: sessionmaker[Session]) -> None:
    event_id = _make_late(factory)
    with factory() as db:
        event = db.get(SignalEvent, event_id)
        event.signal_date = db.scalars(  # a day with a bar, as every stored signal has
            select(DailyPrice.date)
            .where(DailyPrice.ticker_id == event.ticker_id, DailyPrice.date >= event.signal_date)
            .order_by(DailyPrice.date)
        ).first()
        outcome = db.get(SignalOutcome, (event_id, 5))
        for name in ("raw_return_pct", "net_return_pct", "exit_return_pct", "resolved_at"):
            setattr(outcome, name, None)
        outcome.status = "pending"
        db.commit()
    fix_late_dates(factory, write=True, approved_ids={event_id}, workers=1)

    summary = restore_late_dates(factory, write=True, n_bootstrap=50)

    assert (summary.events_restored, summary.outcomes_regraded, summary.skipped) == (1, 1, [])
    with factory() as db:
        event = db.get(SignalEvent, event_id)
        outcome = db.get(SignalOutcome, (event_id, 5))
        closes = db.scalars(
            select(DailyPrice.close)
            .where(DailyPrice.ticker_id == event.ticker_id, DailyPrice.date > event.signal_date)
            .order_by(DailyPrice.date)
            .limit(5)
        ).all()
        assert outcome.status != "pending" and outcome.resolved_at is not None
        sign = -1 if event.direction == "bearish" else 1
        if outcome.raw_return_pct is not None:
            want = sign * (closes[4] / event.entry_price - 1) * 100
            assert outcome.raw_return_pct == pytest.approx(want)


@pytest.mark.parametrize("change", ["date", "rescale", "undo"])
def test_restore_skips_a_row_changed_since(factory: sessionmaker[Session], change: str) -> None:
    event_id = _make_late(factory)
    fix_late_dates(factory, write=True, approved_ids={event_id}, workers=1)
    with factory() as db:
        event = db.get(SignalEvent, event_id)
        if change == "date":
            event.signal_date += timedelta(days=1)
        else:
            old = datetime(2020, 1, 1, tzinfo=timezone.utc)
            db.add(
                PriceRescale(
                    ticker_id=event.ticker_id,
                    ex_date=date(2026, 12, 15),
                    dividend=1.0,
                    factor=0.99,
                    step_date=date(2026, 12, 15),
                    row_count=0,
                    signal_count=0,
                    outcome_count=0,
                    source="sync",
                    snapshot={},
                    **(
                        {}
                        if change == "rescale"
                        else {"applied_at": old, "undone_at": datetime.now(timezone.utc)}
                    ),
                )
            )
        db.commit()
    before = _digests(factory)
    summary = restore_late_dates(factory, write=True)
    assert (summary.events_restored, len(summary.skipped)) == (0, 1)
    assert _digests(factory) == before


def _two_late(factory: sessionmaker[Session]) -> tuple[int, int]:
    first = _make_late(factory)
    with factory() as db:
        other = db.scalars(
            select(SignalEvent)
            .where(SignalEvent.id != first, SignalEvent.detector_id.in_(("divergence", "triangle")))
            .order_by(SignalEvent.signal_date)
        ).first()
        other.signal_date += timedelta(days=3)
        db.commit()
        return first, other.id


def test_write_changes_only_approved_ids(
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    approved, other = _two_late(factory)
    late = _snapshot(factory)
    path = tmp_path / "approved.csv"
    path.write_text(f"id,ticker\n{approved},X\n999999,Y\n")
    monkeypatch.setattr("app.db.database.SessionLocal", factory)
    args = ["fix-late-dates", "--workers", "1", "--approved", str(path)]

    assert main(args) == 0  # the dry run shows the same selection
    out = capsys.readouterr().out
    assert "eligible=1 not_approved=1 approved_not_late=1 events_updated=0" in out
    assert _snapshot(factory) == late

    assert main([*args, "--write"]) == 0
    out = capsys.readouterr().out
    assert "eligible=1 not_approved=1 approved_not_late=1 events_updated=1" in out
    assert f"not approved, not written: {other} " in out
    assert "approved, but not late in this scan: 999999" in out
    events, outcomes = _snapshot(factory)
    assert {k for k in events if events[k] != late[0][k]} == {(approved,)}
    assert {k[0] for k in outcomes if outcomes[k] != late[1][k]} == {approved}
    with factory() as db:
        assert db.scalars(select(SignalLateDateFix.event_id)).all() == [approved]


def test_write_without_a_usable_list_is_refused(
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    _make_late(factory)
    before = _digests(factory)
    monkeypatch.setattr("app.db.database.SessionLocal", factory)
    assert main(["fix-late-dates", "--write"]) == 1
    assert "refused: --write needs --approved FILE" in capsys.readouterr().err
    assert main(["fix-late-dates", "--write", "--approved", str(tmp_path / "none.csv")]) == 1
    assert "refused: cannot read" in capsys.readouterr().err
    with pytest.raises(ApprovedListError, match="needs the approved id list"):
        fix_late_dates(factory, write=True, workers=1)
    assert fix_late_dates(factory, write=True, approved_ids=set(), workers=1).events_updated == 0
    assert _digests(factory) == before


@pytest.mark.parametrize(
    "content, error",
    [("ticker\nX\n", "no 'id' column"), ("id\n", "no ids"), ("id\n12\nx1\n", "line 3: bad id")],
)
def test_approved_list_must_be_valid(tmp_path: Path, content: str, error: str) -> None:
    path = tmp_path / "ids.csv"
    path.write_text(content)
    with pytest.raises(ApprovedListError, match=error):
        read_approved_ids(path)


def test_scan_names_signals_a_full_scan_does_not_find(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        event = _event(db, recent=False)
        event.dedup_key = "gone"
        db.commit()
        want = (event.id, event.detector_id, event.detector_version, "gone")
    summary = fix_late_dates(factory, workers=2)
    [row] = summary.missing
    assert (row.event_id, row.detector_id, row.detector_version, row.dedup_key) == want
    assert summary.missing_from_full_scan == 1
