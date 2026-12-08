"""Bundled ticker-list snapshot: loader (no DB) and fallback in DataSyncService (PostgreSQL)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Index, Ticker
from app.services.data_sync import DataSyncService
from app.tools.ticker_list_fetchers.snapshot import (
    load_snapshot_tickers,
    load_suspended_tickers,
)


def test_jci_snapshot_loads() -> None:
    tickers = load_snapshot_tickers("JCI")
    assert tickers is not None
    assert len(tickers) == len(set(tickers)) > 900
    assert {"BBCA", "BBRI", "TLKM"} <= set(tickers)
    assert all(t.isalpha() and t.isupper() and 2 <= len(t) <= 5 for t in tickers)


def test_unknown_index_has_no_snapshot() -> None:
    assert load_snapshot_tickers("NOPE") is None


def _blocked(index_code: str):
    raise RuntimeError("HTTP Error 403")


@pytest.fixture
def session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    with Session(engine) as s:
        yield s
    engine.dispose()


def test_remote_failure_falls_back_to_snapshot_without_deactivating(session: Session) -> None:
    index = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    session.add(index)
    session.flush()
    # A ticker the snapshot does not list (e.g. a newer listing) must stay active.
    session.add(Ticker(symbol="ZZZZ", index_id=index.id, is_active=True))
    session.add(Ticker(symbol="BBCA", index_id=index.id, is_active=False))
    session.commit()

    result = DataSyncService(session, fetch_ticker_list=_blocked).sync_index_ticker_list(index)

    snapshot = load_snapshot_tickers("JCI")
    assert snapshot is not None
    assert result["source"] == "snapshot"
    assert result["deactivated"] == 0
    assert result["reactivated"] == 1
    assert result["added"] == len(snapshot) - 1
    active = set(session.scalars(select(Ticker.symbol).where(Ticker.is_active.is_(True))).all())
    assert active == set(snapshot) | {"ZZZZ"}


def test_remote_failure_without_snapshot_still_raises(session: Session) -> None:
    index = Index(code="NOPE", name="No snapshot", yfinance_suffix="")
    session.add(index)
    session.commit()
    with pytest.raises(RuntimeError, match="403"):
        DataSyncService(session, fetch_ticker_list=_blocked).sync_index_ticker_list(index)


def test_jci_suspended_list_is_disjoint_from_snapshot_and_deactivates_existing(
    session: Session,
) -> None:
    snapshot = load_snapshot_tickers("JCI")
    suspended = load_suspended_tickers("JCI")
    assert snapshot is not None
    assert len(suspended) == 27
    assert set(snapshot).isdisjoint(suspended)
    assert {"WSKT", "META", "SCPI"} <= set(suspended)

    index = Index(code="JCI", name="Jakarta Composite Index", yfinance_suffix=".JK")
    session.add(index)
    session.flush()
    session.add(Ticker(symbol="WSKT", index_id=index.id, is_active=True))
    session.add(Ticker(symbol="ZZZZ", index_id=index.id, is_active=True))
    session.commit()

    result = DataSyncService(session, fetch_ticker_list=_blocked).sync_index_ticker_list(index)
    assert result["source"] == "snapshot"
    assert result["deactivated"] == 1
    wskt = session.scalar(select(Ticker).where(Ticker.symbol == "WSKT"))
    zzzz = session.scalar(select(Ticker).where(Ticker.symbol == "ZZZZ"))
    assert wskt is not None and wskt.is_active is False
    assert zzzz is not None and zzzz.is_active is True
