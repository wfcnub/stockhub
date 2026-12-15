"""``python -m app.sync init-index`` and the US exchange benchmark fallback (#142)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.macro.series import index_level_series_for
from app.markets import market_code
from app.models import Index
from app.sync import __main__ as cli
from app.sync.index_presets import INDEX_PRESETS, ensure_index
from app.sync.market_time import market_cutoff
from app.tools.ticker_list_fetchers import get_ticker_list_fetcher


@pytest.fixture
def factory(migrated_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_url)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


def test_us_etf_preset_gets_us_market_defaults(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        result = ensure_index(db, "us_etf")
        assert result.created and not result.mismatches
        row = db.scalar(select(Index).where(Index.code == "US_ETF"))
    assert row is not None
    assert (row.exchange, row.currency, row.timezone, row.asset_class, row.yfinance_suffix) == (
        "US",
        "USD",
        "America/New_York",
        "etf",
        "",
    )
    # The row puts its members on the US ETF calendar and cost profile, not IDX.
    assert market_code(row.exchange, row.asset_class) == "US_ETF"
    assert market_cutoff(row.exchange, row.asset_class) is not None
    assert market_cutoff(row.exchange, row.asset_class) != market_cutoff("IDX", "equity")


def test_every_preset_has_a_ticker_list(factory: sessionmaker[Session]) -> None:
    for code, preset in INDEX_PRESETS.items():
        assert get_ticker_list_fetcher(code) is not None, code
        with factory() as db:
            assert ensure_index(db, code).created
    with factory() as db:
        jci = db.scalar(select(Index).where(Index.code == "JCI"))
        assert jci is not None and jci.yfinance_suffix == ".JK" and jci.exchange == "IDX"


def test_existing_row_is_never_changed(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        # What the old ensure_index in deploy/sync.sh would create: IDX defaults for a US list.
        db.add(Index(code="US_ETF", name="hand made", yfinance_suffix="", is_active=True))
        db.commit()
        result = ensure_index(db, "US_ETF")
        assert not result.created
        assert any(m.startswith("exchange='IDX'") for m in result.mismatches)
        assert any(m.startswith("asset_class='equity'") for m in result.mismatches)
    with factory() as db:
        row = db.scalar(select(Index).where(Index.code == "US_ETF"))
        assert row is not None and row.exchange == "IDX" and row.name == "hand made"


def test_matching_row_is_ok_and_unknown_code_raises(factory: sessionmaker[Session]) -> None:
    with factory() as db:
        assert ensure_index(db, "NDX").created
        again = ensure_index(db, "NDX")
        assert not again.created and not again.mismatches
        with pytest.raises(ValueError, match="no preset"):
            ensure_index(db, "LQ45")


def test_cli_exit_codes(
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import app.db.database as database

    monkeypatch.setattr(database, "SessionLocal", factory)
    assert cli.main(["init-index", "--index", "US_ETF"]) == 0
    assert "created index US_ETF" in capsys.readouterr().out
    assert cli.main(["init-index", "--index", "US_ETF"]) == 0
    assert "exists" in capsys.readouterr().out
    assert cli.main(["init-index", "--index", "NOPE"]) == 1
    with factory() as db:
        db.add(Index(code="SP500", name="x", yfinance_suffix="", is_active=True))
        db.commit()
    assert cli.main(["init-index", "--index", "SP500"]) == 2
    assert "differs from its preset" in capsys.readouterr().err


def test_us_composite_exchange_falls_back_to_the_sp500_level() -> None:
    # US_ETF has no level series of its own: RS breakout, lab benchmark and badge use the S&P 500.
    assert index_level_series_for("US_ETF", "US") == "SPX"
    assert index_level_series_for("US_ETF", "BATS") == "SPX"
    assert index_level_series_for("NDX", "US") == "NDX100"
    # Asia Wave 2 large-cap indexes and exchange fallbacks (#142).
    assert index_level_series_for("STI", "SGX") == "STI"
    assert index_level_series_for("HSI", "HKEX") == "HSI"
    assert index_level_series_for("N225", "TSE") == "N225"
    assert index_level_series_for("KLCI", "KLSE") == "KLCI"
    assert index_level_series_for(None, "HKEX") == "HSI"
    assert index_level_series_for(None, "LSE") is None


def test_non_equity_etfs_are_in_the_list_and_need_the_etf_flag() -> None:
    from app.markets import ETF_UNDERLYING, has_equity_benchmark, underlying

    etfs = set(get_ticker_list_fetcher("US_ETF").fetch_tickers())
    assert set(ETF_UNDERLYING) <= etfs
    assert {s for s in etfs if not has_equity_benchmark(s, "US", "etf")} == {
        "TLT",
        "IEF",
        "HYG",
        "GLD",
        "SLV",
        "USO",
    }
    assert underlying("USO", "US", "etf") == "commodity"
    # Only a US ETF: a same-named equity or a listing elsewhere stays equity.
    assert underlying("GLD", "US", "equity") == "equity"
    assert underlying("GLD", "IDX", "etf") == "equity"
