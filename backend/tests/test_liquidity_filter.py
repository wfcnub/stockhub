"""Tests for minimum daily traded value liquidity filtering (#128)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import get_db
from app.main import app
from app.models.index import Index
from app.models.price import DailyPrice
from app.models.ticker import Ticker
from app.services.divergence_detector import DivergenceDetectorService
from app.services.liquidity import (
    compute_median_traded_value,
    fetch_ticker_median_traded_values,
)
from app.services.triangle_detector import TriangleDetectorService


def test_compute_median_traded_value_uses_trailing_window_and_ignores_nulls() -> None:
    assert compute_median_traded_value([]) is None
    assert compute_median_traded_value([(None, 100), (100.0, None)]) is None

    # 25 bars: first 5 have huge value, last 20 have 100 * 1000 = 100_000.
    bars: list[tuple[float | None, int | None]] = [(1_000_000.0, 1_000)] * 5 + [(100.0, 1_000)] * 20
    assert compute_median_traded_value(bars, window=20) == 100_000.0

    # Even count median.
    assert compute_median_traded_value([(10.0, 10), (20.0, 10), (30.0, 10), (40.0, 10)]) == 250.0


def test_fetch_ticker_median_traded_values_and_screener_filtering(
    migrated_url: str, monkeypatch
) -> None:
    """Both screener endpoints filter tickers by 20-day median close * volume."""
    engine = create_engine(migrated_url)
    pg_session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    today = date.today()
    try:
        _run_liquidity_screener_test(pg_session_factory, today, monkeypatch)
    finally:
        engine.dispose()


def _run_liquidity_screener_test(pg_session_factory, today: date, monkeypatch) -> None:
    with pg_session_factory() as db:
        idx = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
        db.add(idx)
        db.flush()

        liquid = Ticker(symbol="LIQ", name="Liquid Corp", index_id=idx.id, is_active=True)
        illiquid = Ticker(symbol="ILLIQ", name="Illiquid Corp", index_id=idx.id, is_active=True)
        empty = Ticker(symbol="EMPTY", name="No Bars", index_id=idx.id, is_active=True)
        db.add_all([liquid, illiquid, empty])
        db.flush()

        for i in range(25):
            bar_date = today - timedelta(days=24 - i)
            # First 5 days illiquid, last 20 days liquid (close=1000, vol=100_000 => 100M)
            liq_vol = 10 if i < 5 else 100_000
            db.add(
                DailyPrice(
                    ticker_id=liquid.id,
                    date=bar_date,
                    open=1000.0,
                    high=1010.0,
                    low=990.0,
                    close=1000.0,
                    volume=liq_vol,
                )
            )
            # Always illiquid (close=100, vol=100 => 10_000)
            db.add(
                DailyPrice(
                    ticker_id=illiquid.id,
                    date=bar_date,
                    open=100.0,
                    high=105.0,
                    low=95.0,
                    close=100.0,
                    volume=100,
                )
            )
        db.commit()

        medians = fetch_ticker_median_traded_values(db, [liquid.id, illiquid.id, empty.id])
        assert medians[liquid.id] == 100_000_000.0
        assert medians[illiquid.id] == 10_000.0
        assert empty.id not in medians

        liq_id, illiq_id = liquid.id, illiquid.id

    now_ts = int(datetime.now(timezone.utc).timestamp())

    fake_div_event = {
        "strategy_type": "BULLISH_CONFIRMED",
        "type": "regular",
        "logic_type": "regular",
        "line_style": "dashed",
        "color_hex": "#22C55E",
        "grade": "oversold",
        "confirmation_degree": 3,
        "p1": {"timestamp": now_ts - 864000, "low": 950.0, "close": 960.0, "rsi_14": 25.0},
        "p2": {"timestamp": now_ts - 259200, "low": 940.0, "close": 955.0, "rsi_14": 31.0},
        "trough_timestamp": now_ts - 259200,
        "confirmation_timestamp": now_ts,
        "signal_timestamp": now_ts,
        "invalidation_level": 950.0,
        "action": "test",
    }
    fake_tri_event = {
        "triangle_type": "symmetrical",
        "state": "breakout",
        "breakout_direction": "bullish",
        "line_style": "solid",
        "color_hex": "#22C55E",
        "confidence_level": "high",
        "confidence_score": 80,
        "upper_touch_count": 2,
        "lower_touch_count": 2,
        "total_touch_count": 4,
        "breakout_close_count": 2,
        "volume_ratio": 1.5,
        "upper_line": {
            "start_timestamp": now_ts - 864000,
            "start_price": 1020.0,
            "end_timestamp": now_ts,
            "end_price": 1000.0,
        },
        "lower_line": {
            "start_timestamp": now_ts - 864000,
            "start_price": 960.0,
            "end_timestamp": now_ts,
            "end_price": 990.0,
        },
        "formation_start_timestamp": now_ts - 864000,
        "apex_timestamp": now_ts + 864000,
        "signal_timestamp": now_ts,
        "invalidation_level": 990.0,
        "action": "test",
    }

    monkeypatch.setattr(
        DivergenceDetectorService,
        "_fetch_joined_price_rsi",
        lambda self, ticker_id, limit_bars=None: (
            [object()] if ticker_id in {liq_id, illiq_id} else []
        ),
    )
    monkeypatch.setattr(
        DivergenceDetectorService,
        "detect_for_ticker",
        lambda self, ticker_id, limit_bars=None, points=None: [dict(fake_div_event)],
    )
    monkeypatch.setattr(
        DivergenceDetectorService,
        "_is_event_invalidated",
        lambda self, points, event: False,
    )
    monkeypatch.setattr(
        TriangleDetectorService,
        "detect_for_ticker",
        lambda self, ticker_id: [dict(fake_tri_event)] if ticker_id in {liq_id, illiq_id} else [],
    )

    def override_db():
        with pg_session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)

        # Unfiltered: both LIQ and ILLIQ returned with avg_traded_value_20d
        div_all = client.get("/api/v1/screener/divergences")
        assert div_all.status_code == 200
        div_all_body = div_all.json()
        assert div_all_body["min_traded_value"] is None
        div_by_sym = {r["symbol"]: r for r in div_all_body["results"]}
        assert set(div_by_sym) == {"LIQ", "ILLIQ"}
        assert div_by_sym["LIQ"]["avg_traded_value_20d"] == 100_000_000.0
        assert div_by_sym["ILLIQ"]["avg_traded_value_20d"] == 10_000.0

        tri_all = client.get("/api/v1/screener/triangles")
        assert tri_all.status_code == 200
        tri_all_body = tri_all.json()
        assert tri_all_body["min_traded_value"] is None
        tri_by_sym = {r["symbol"]: r for r in tri_all_body["results"]}
        assert set(tri_by_sym) == {"LIQ", "ILLIQ"}
        assert tri_by_sym["LIQ"]["avg_traded_value_20d"] == 100_000_000.0
        assert tri_by_sym["ILLIQ"]["avg_traded_value_20d"] == 10_000.0

        # Filtered at 1_000_000: only LIQ survives, min_traded_value echoed
        div_liq = client.get("/api/v1/screener/divergences", params={"min_traded_value": 1_000_000})
        assert div_liq.status_code == 200
        div_liq_body = div_liq.json()
        assert div_liq_body["min_traded_value"] == 1_000_000.0
        assert [r["symbol"] for r in div_liq_body["results"]] == ["LIQ"]
        assert div_liq_body["results"][0]["avg_traded_value_20d"] == 100_000_000.0

        tri_liq = client.get("/api/v1/screener/triangles", params={"min_traded_value": 1_000_000})
        assert tri_liq.status_code == 200
        tri_liq_body = tri_liq.json()
        assert tri_liq_body["min_traded_value"] == 1_000_000.0
        assert [r["symbol"] for r in tri_liq_body["results"]] == ["LIQ"]
        assert tri_liq_body["results"][0]["avg_traded_value_20d"] == 100_000_000.0

        # Negative threshold rejected with 422
        assert (
            client.get("/api/v1/screener/divergences", params={"min_traded_value": -1}).status_code
            == 422
        )
        assert (
            client.get("/api/v1/screener/triangles", params={"min_traded_value": -1}).status_code
            == 422
        )
    finally:
        app.dependency_overrides.clear()
