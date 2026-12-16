"""Tests for versioned price corrections guard (#350)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date, datetime, timezone

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.health.checks import run_data_checks
from app.models import DailyPrice, Index, PriceCorrectionStatus, Ticker
from app.services.data_sync import DataSyncService
from app.sync.price_corrections import (
    PRICE_CORRECTIONS,
    apply_price_corrections,
)

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def _df(rows: list[tuple[str, float, float, float, float, int]]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Date": [date.fromisoformat(r[0]) for r in rows],
            "Open": [r[1] for r in rows],
            "High": [r[2] for r in rows],
            "Low": [r[3] for r in rows],
            "Close": [r[4] for r in rows],
            "Volume": [r[5] for r in rows],
            "Adj Close": [r[4] for r in rows],
        }
    )


def _make_jci_ticker(db: Session, symbol: str) -> tuple[Index, Ticker]:
    jci = db.scalar(select(Index).where(Index.code == "JCI"))
    if jci is None:
        jci = Index(
            code="JCI",
            name="Jakarta Composite Index",
            yfinance_suffix=".JK",
            exchange="IDX",
            currency="IDR",
            timezone="Asia/Jakarta",
            asset_class="equity",
            is_active=True,
        )
        db.add(jci)
        db.flush()
    ticker = Ticker(
        symbol=symbol,
        name=f"{symbol} Tbk",
        index_id=jci.id,
        exchange="IDX",
        currency="IDR",
        timezone="Asia/Jakarta",
        asset_class="equity",
        is_active=True,
    )
    db.add(ticker)
    db.commit()
    return jci, ticker


def test_registry_has_three_issue_249_entries() -> None:
    symbols = {(c.exchange, c.symbol, c.kind) for c in PRICE_CORRECTIONS}
    assert symbols == {
        ("IDX", "TMAS", "drop_bar"),
        ("IDX", "FISH", "rescale_before"),
        ("IDX", "PPGL", "rescale_before"),
    }
    for c in PRICE_CORRECTIONS:
        assert c.reason
        assert c.issue_url.endswith("/issues/249")


def test_incremental_fetch_is_silent_noop(caplog: pytest.LogCaptureFixture) -> None:
    df = _df(
        [
            ("2026-12-10", 280.0, 285.0, 275.0, 281.0, 10000),
            ("2026-12-11", 281.0, 286.0, 276.0, 282.0, 12000),
        ]
    )
    with caplog.at_level(logging.WARNING, logger="app.sync.price_corrections"):
        for sym in ("TMAS", "FISH", "PPGL"):
            out, outcomes = apply_price_corrections(df, exchange="IDX", symbol=sym)
            assert len(out) == 2
            assert outcomes == []
    assert caplog.records == []


def test_uncovered_window_leaves_old_bars_unwritten_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Fetch window only covers dates before FISH 2025-09-01 (does not span the step).
    df = _df(
        [
            ("2025-08-28", 10114.0, 10114.0, 10114.0, 10114.0, 1000),
            ("2025-08-29", 10114.0, 10114.0, 10114.0, 10114.0, 2000),
        ]
    )
    with caplog.at_level(logging.WARNING, logger="app.sync.price_corrections"):
        out, outcomes = apply_price_corrections(df, exchange="IDX", symbol="FISH")
    assert out.empty
    assert len(outcomes) == 1
    assert outcomes[0].status == "uncovered"
    assert any("uncovered" in r.message for r in caplog.records)


@pytest.mark.parametrize("last_old_close", [float("nan"), 7000.0])
def test_unclear_step_never_writes_old_bars_as_fixed(last_old_close: float) -> None:
    # A missing close at the cutoff, or a step of another size, is not proof that upstream
    # repaired its history: the old bars stay unwritten and the entry is not called obsolete.
    df = _df(
        [
            ("2025-08-28", 10114.0, 10114.0, 10114.0, 10114.0, 1000),
            ("2025-08-29", 10114.0, 10114.0, 10114.0, last_old_close, 2000),
            ("2025-09-01", 1011.44, 1011.44, 1011.44, 1011.44, 0),
        ]
    )
    out, outcomes = apply_price_corrections(df, exchange="IDX", symbol="FISH")
    assert list(out["Date"]) == [date(2025, 9, 1)]
    assert [o.status for o in outcomes] == ["uncovered"]


def test_full_sync_bad_source_preserves_repaired_rows_and_is_idempotent(
    db_session: Session,
) -> None:
    _, tmas = _make_jci_ticker(db_session, "TMAS")
    _, fish = _make_jci_ticker(db_session, "FISH")
    _, ppgl = _make_jci_ticker(db_session, "PPGL")

    bad_tmas = _df(
        [
            ("2023-05-22", 253.0, 270.0, 253.0, 265.54, 10628000),
            ("2023-05-23", 38.5833, 38.5833, 38.5833, 38.5833, 0),
            ("2023-05-24", 263.76, 270.89, 245.94, 254.85, 9120100),
        ]
    )
    bad_fish = _df(
        [
            ("2025-08-29", 10114.39, 10114.39, 10114.39, 10114.39, 5000),
            ("2025-09-01", 1011.44, 1011.44, 1011.44, 1011.44, 0),
            ("2025-09-18", 1016.33, 1260.63, 1011.44, 1260.63, 40500),
        ]
    )
    bad_ppgl = _df(
        [
            ("2026-10-23", 468.0, 468.0, 468.0, 468.0, 30000),
            ("2026-10-26", 280.80, 280.80, 280.80, 280.80, 0),
            ("2026-11-24", 252.0, 252.0, 252.0, 252.0, 10000),
        ]
    )
    feeds = {"TMAS": bad_tmas, "FISH": bad_fish, "PPGL": bad_ppgl}

    svc = DataSyncService(
        db_session,
        fetch_bars=lambda sym, _s, _e, _sfx: feeds[sym],
        now=lambda: NOW,
    )

    for ticker in (tmas, fish, ppgl):
        svc.sync_ticker(ticker, start_date="2021-01-01", full_recompute=True)

    # Check repaired values on first full sync.
    tmas_dates = set(
        db_session.scalars(select(DailyPrice.date).where(DailyPrice.ticker_id == tmas.id))
    )
    assert date(2023, 5, 23) not in tmas_dates
    assert tmas_dates == {date(2023, 5, 22), date(2023, 5, 24)}

    fish_pre = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == fish.id, DailyPrice.date == date(2025, 8, 29)
        )
    )
    assert fish_pre is not None
    assert fish_pre.close == pytest.approx(1011.439, rel=1e-4)
    assert fish_pre.volume == 50000

    ppgl_pre = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == ppgl.id, DailyPrice.date == date(2026, 10, 23)
        )
    )
    assert ppgl_pre is not None
    assert ppgl_pre.close == pytest.approx(280.80, rel=1e-4)
    assert ppgl_pre.volume == 50000

    # Running a second full sync with the same bad source changes nothing.
    for ticker in (tmas, fish, ppgl):
        res = svc.sync_ticker(ticker, start_date="2021-01-01", full_recompute=True)
        assert res["new_prices"] == 0

    fish_pre_after = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == fish.id, DailyPrice.date == date(2025, 8, 29)
        )
    )
    assert fish_pre_after is not None
    assert fish_pre_after.close == pytest.approx(1011.439, rel=1e-4)
    assert fish_pre_after.volume == 50000


def test_full_sync_fixed_source_keeps_good_prices_and_flags_data_health(
    db_session: Session,
) -> None:
    jci, tmas = _make_jci_ticker(db_session, "TMAS")
    _, fish = _make_jci_ticker(db_session, "FISH")
    _, ppgl = _make_jci_ticker(db_session, "PPGL")

    fixed_tmas = _df(
        [
            ("2023-05-22", 253.0, 270.0, 253.0, 265.54, 10628000),
            ("2023-05-23", 260.0, 264.0, 255.0, 260.0, 5000000),
            ("2023-05-24", 263.76, 270.89, 245.94, 254.85, 9120100),
        ]
    )
    fixed_fish = _df(
        [
            ("2025-08-29", 1011.44, 1011.44, 1011.44, 1011.44, 50000),
            ("2025-09-01", 1011.44, 1011.44, 1011.44, 1011.44, 0),
        ]
    )
    fixed_ppgl = _df(
        [
            ("2026-10-23", 280.80, 280.80, 280.80, 280.80, 50000),
            ("2026-10-26", 280.80, 280.80, 280.80, 280.80, 0),
        ]
    )
    feeds = {"TMAS": fixed_tmas, "FISH": fixed_fish, "PPGL": fixed_ppgl}

    svc = DataSyncService(
        db_session,
        fetch_bars=lambda sym, _s, _e, _sfx: feeds[sym],
        now=lambda: NOW,
    )
    for ticker in (tmas, fish, ppgl):
        svc.sync_ticker(ticker, start_date="2021-01-01", full_recompute=True)

    # Fixed bars are kept as-is without double-scaling or dropping.
    tmas_bar = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == tmas.id, DailyPrice.date == date(2023, 5, 23)
        )
    )
    assert tmas_bar is not None
    assert tmas_bar.close == pytest.approx(260.0)

    fish_pre = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == fish.id, DailyPrice.date == date(2025, 8, 29)
        )
    )
    assert fish_pre is not None
    assert fish_pre.close == pytest.approx(1011.44, rel=1e-4)
    assert fish_pre.volume == 50000

    ppgl_pre = db_session.scalar(
        select(DailyPrice).where(
            DailyPrice.ticker_id == ppgl.id, DailyPrice.date == date(2026, 10, 23)
        )
    )
    assert ppgl_pre is not None
    assert ppgl_pre.close == pytest.approx(280.80, rel=1e-4)

    # All three corrections are persisted as obsolete and surface in data-health.
    statuses = {
        r.correction_id: r.status for r in db_session.scalars(select(PriceCorrectionStatus))
    }
    assert statuses == {
        "idx-tmas-2023-05-23-drop": "obsolete",
        "idx-fish-2025-09-01-rescale": "obsolete",
        "idx-ppgl-2026-10-26-rescale": "obsolete",
    }

    health = run_data_checks(db_session, jci, NOW)
    obs = {c["id"]: c for c in health["checks"]}["obsolete_corrections"]
    assert obs["status"] == "warn"
    assert obs["count"] == 3
    assert set(obs["sample_tickers"]) == {"TMAS", "FISH", "PPGL"}
