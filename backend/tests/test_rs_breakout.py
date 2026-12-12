"""Relative strength breakout vs the home index (#150)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.detectors import MarketBar, get_detector, list_detectors, stream_ticker_bars
from app.detectors.rs_breakout import RsBreakoutDetectorPlugin, rs_line
from app.models.index import Index
from app.models.macro import MacroObservation, MacroSeries
from app.models.price import DailyPrice
from app.models.ticker import Ticker

START = date(2024, 1, 1)


def bar(i: int, close: float, index_close: float | None = 1000.0) -> MarketBar:
    return MarketBar(
        date=START + timedelta(days=i),
        open=close,
        high=close + 1.0,
        low=close - 1.0,
        close=close,
        volume=1000.0,
        indicators={} if index_close is None else {"index_close": index_close},
    )


def scan(bars: list[MarketBar], start_idx: int = 0) -> list:
    return RsBreakoutDetectorPlugin().scan(bars, start_idx=start_idx)


def test_registered_as_experimental_plugin() -> None:
    det = get_detector("rs_breakout")
    assert isinstance(det, RsBreakoutDetectorPlugin)
    assert det.maturity == "experimental"
    assert det.required_inputs == frozenset({"ohlcv", "index_close"})
    assert "rs_breakout" in {d.id for d in list_detectors()}


def test_rs_line_skips_missing_index() -> None:
    assert rs_line([bar(0, 50.0, 1000.0), bar(1, 50.0, None), bar(2, 50.0, 0.0)]) == [
        0.05,
        None,
        None,
    ]


def test_leading_breakout_when_index_falls_and_price_does_not() -> None:
    # RS peaks at bar 20, then a base; at bar 80 the index drops so RS clears that high while
    # price stays below its own 60-bar closing high (bar 20 close 110).
    bars = [bar(i, 100.0) for i in range(100)]
    bars[20] = bar(20, 110.0)
    bars[80] = bar(80, 105.0, 900.0)
    sigs = scan(bars)
    assert [s.signal_index for s in sigs] == [80]
    s = sigs[0]
    assert s.sub_type == "leading" and s.direction == "bullish"
    assert s.dedup_key == bars[80].date.isoformat()
    assert s.geometry["rs_prior_high"] == 110.0 / 1000.0
    assert s.context["base_bars"] == 60
    assert s.invalidation_level == 99.0
    assert s.target_level is None
    assert s.bucket == {"sub_type": "leading", "trend": "above"}


def test_confirmed_when_price_also_breaks_out() -> None:
    bars = [bar(i, 100.0) for i in range(100)]
    bars[30] = bar(30, 105.0)
    bars[70] = bar(70, 112.0)
    sigs = scan(bars)
    assert [(s.signal_index, s.sub_type) for s in sigs] == [(70, "confirmed")]


def test_no_signal_without_base() -> None:
    # A steady RS uptrend makes a new high every bar: base never reaches 10 bars.
    bars = [bar(i, 100.0 + i) for i in range(120)]
    assert scan(bars) == []


def test_missing_index_bar_is_skipped_not_filled() -> None:
    bars = [bar(i, 100.0) for i in range(100)]
    bars[20] = bar(20, 110.0)
    bars[80] = bar(80, 120.0, None)
    assert scan(bars) == []


def test_window_independent_and_causal() -> None:
    bars = [bar(i, 100.0) for i in range(140)]
    bars[20] = bar(20, 110.0)
    bars[80] = bar(80, 105.0, 900.0)
    bars[130] = bar(130, 125.0)
    full = {s.dedup_key for s in scan(bars)}
    tail = {s.dedup_key for s in scan(bars, start_idx=125)}
    assert tail <= full and bars[130].date.isoformat() in tail
    prefix = {s.dedup_key for s in scan(bars[:100])}
    assert prefix == {bars[80].date.isoformat()}


def test_loader_attaches_home_index_close(migrated_url: str) -> None:
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    start = date(2025, 1, 2)
    try:
        with factory() as db:
            idx = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
            db.add(idx)
            db.flush()
            t = Ticker(symbol="BBCA", name="BCA", index_id=idx.id, is_active=True)
            ms = MacroSeries(
                code="JKSE", name="JCI", source="yahoo", source_symbol="^JKSE", unit="points"
            )
            db.add_all([t, ms])
            db.flush()
            for i in range(5):
                d = start + timedelta(days=i)
                db.add(
                    DailyPrice(
                        ticker_id=t.id, date=d, open=1, high=2, low=0.5, close=1.5, volume=10
                    )
                )
                if i != 3:  # index holiday on day 3
                    db.add(MacroObservation(series_id=ms.id, date=d, value=7000.0 + i))
            db.commit()
        with factory() as db:
            (batch,) = stream_ticker_bars(
                db, symbols=["BBCA"], required_inputs={"ohlcv", "index_close"}
            )
            got = [b.indicators.get("index_close") for b in batch.bars]
            assert got == [7000.0, 7001.0, 7002.0, None, 7004.0]
            (plain,) = stream_ticker_bars(db, symbols=["BBCA"], required_inputs={"ohlcv"})
            assert all("index_close" not in b.indicators for b in plain.bars)
    finally:
        engine.dispose()


def test_incremental_update_picks_up_bar_whose_index_close_posted_late(
    migrated_url: str,
) -> None:
    """#268: a bar scanned before its index close exists is found once the close posts."""
    from sqlalchemy import func, select

    from app.models.signal import SignalEvent
    from app.signals import run_incremental_signal_update

    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    start = date(2025, 1, 1)
    breakout = 80  # bar index of the relative-strength breakout
    try:
        with factory() as db:
            idx = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
            db.add(idx)
            db.flush()
            t = Ticker(symbol="BBCA", name="BCA", index_id=idx.id, is_active=True)
            ms = MacroSeries(
                code="JKSE", name="JCI", source="yahoo", source_symbol="^JKSE", unit="points"
            )
            db.add_all([t, ms])
            db.flush()
            for i in range(84):
                close = 102.0 if i == 30 else (105.0 if i >= breakout else 100.0)
                d = start + timedelta(days=i)
                db.add(
                    DailyPrice(
                        ticker_id=t.id,
                        date=d,
                        open=close,
                        high=close + 1,
                        low=close - 1,
                        close=close,
                        volume=10,
                    )
                )
                if i < breakout:  # the index closes from the breakout bar on have not posted yet
                    db.add(MacroObservation(series_id=ms.id, date=d, value=1000.0))
            db.commit()
            ms_id = ms.id

        def events() -> int:
            with factory() as db:
                return db.execute(select(func.count(SignalEvent.id))).scalar_one()

        # The newest bars exist but their index closes do not: nothing to find yet.
        run_incremental_signal_update(
            factory, detector_ids=["rs_breakout"], extra_bars=1, rebuild_stats=False
        )
        assert events() == 0

        with factory() as db:
            for i in range(breakout, 84):
                db.add(
                    MacroObservation(series_id=ms_id, date=start + timedelta(days=i), value=1000.0)
                )
            db.commit()
        # extra_bars=1 alone would only look at the last bar; the index-rescan floor finds it.
        run_incremental_signal_update(
            factory, detector_ids=["rs_breakout"], extra_bars=1, rebuild_stats=False
        )
        assert events() == 1
    finally:
        engine.dispose()


def test_loader_lq45_home_falls_back_to_exchange_index(migrated_url: str) -> None:
    """#278: an LQ45-home IDX ticker gets the JCI level; an unknown exchange gets none."""
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    start = date(2025, 3, 3)
    try:
        with factory() as db:
            lq = Index(code="LQ45", name="LQ45", yfinance_suffix=".JK", is_active=True)
            db.add(lq)
            db.flush()
            ms = MacroSeries(
                code="JKSE", name="JCI", source="yahoo", source_symbol="^JKSE", unit="points"
            )
            idx_t = Ticker(symbol="BBRI", name="BRI", index_id=lq.id, is_active=True)
            other = Ticker(
                symbol="ZZZZ", name="Other", index_id=lq.id, is_active=True, exchange="XYZ"
            )
            db.add_all([ms, idx_t, other])
            db.flush()
            for t in (idx_t, other):
                for i in range(3):
                    db.add(
                        DailyPrice(
                            ticker_id=t.id,
                            date=start + timedelta(days=i),
                            open=1,
                            high=2,
                            low=0.5,
                            close=1.5,
                            volume=10,
                        )
                    )
            for i in range(3):
                db.add(
                    MacroObservation(
                        series_id=ms.id, date=start + timedelta(days=i), value=7000.0 + i
                    )
                )
            db.commit()
        with factory() as db:
            inputs = {"ohlcv", "index_close"}
            (bbri,) = stream_ticker_bars(db, symbols=["BBRI"], required_inputs=inputs)
            assert [b.indicators.get("index_close") for b in bbri.bars] == [7000.0, 7001.0, 7002.0]
            (zzzz,) = stream_ticker_bars(db, symbols=["ZZZZ"], required_inputs=inputs)
            assert all("index_close" not in b.indicators for b in zzzz.bars)
    finally:
        engine.dispose()


def test_loader_gives_no_index_close_to_a_commodity_etf(migrated_url: str) -> None:
    """#142 (Mirabel): GLD gets no S&P 500 level (rs_breakout cannot fire); SPY keeps it."""
    engine = create_engine(migrated_url)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    start = date(2025, 3, 3)
    try:
        with factory() as db:
            etf = Index(code="US_ETF", name="US ETFs", exchange="US", asset_class="etf")
            db.add(etf)
            db.flush()
            ms = MacroSeries(
                code="SPX", name="S&P 500", source="yahoo", source_symbol="^GSPC", unit="points"
            )
            db.add(ms)
            tickers = [
                Ticker(symbol=s, index_id=etf.id, is_active=True, exchange="US", asset_class="etf")
                for s in ("SPY", "GLD")
            ]
            db.add_all(tickers)
            db.flush()
            for i in range(3):
                d = start + timedelta(days=i)
                db.add(MacroObservation(series_id=ms.id, date=d, value=6000.0 + i))
                for t in tickers:
                    db.add(
                        DailyPrice(
                            ticker_id=t.id, date=d, open=1, high=2, low=0.5, close=1.5, volume=10
                        )
                    )
            db.commit()
        with factory() as db:
            inputs = {"ohlcv", "index_close"}
            got = {
                b.symbol: b
                for b in stream_ticker_bars(db, index_code="US_ETF", required_inputs=inputs)
            }
            assert [b.indicators.get("index_close") for b in got["SPY"].bars] == [
                6000.0,
                6001.0,
                6002.0,
            ]
            assert all("index_close" not in b.indicators for b in got["GLD"].bars)
    finally:
        engine.dispose()
