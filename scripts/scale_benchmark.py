"""Synthetic multi-ticker scale benchmark for DB ingest, storage, and detector scans (#146).

Run from the backend environment:

    cd backend && uv run python ../scripts/scale_benchmark.py --tickers 50 --bars 1000
    cd backend && uv run python ../scripts/scale_benchmark.py --skip-db --tickers 8 --bars 400
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

INDICATOR_SPECS: tuple[tuple[str, int | None], ...] = (
    ("rsi", 14),
    ("sma", 5),
    ("sma", 10),
    ("sma", 15),
    ("sma", 20),
    ("sma", 50),
    ("sma", 100),
    ("sma", 200),
    ("ema", 5),
    ("ema", 10),
    ("ema", 15),
    ("ema", 20),
    ("ema", 50),
    ("ema", 100),
    ("ema", 200),
    ("macd", None),
    ("macd_signal", None),
    ("macd_hist", None),
)


def _peak_rss_mib() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def _generate_series(
    rng: np.random.Generator,
    *,
    num_bars: int,
    start_date: date,
    bullish_triangle: bool,
) -> tuple[
    list[date], list[float], list[float], list[float], list[float], list[float], list[float | None]
]:
    from app.evaluation.synthetic import _build_triangle_segment, _trading_dates, _wilder_rsi

    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[float] = []
    price = float(rng.uniform(500.0, 5000.0))

    pre_bars = max(0, (num_bars - 90) // 2) if num_bars >= 120 else num_bars
    for i in range(pre_bars):
        cycle = -0.007 * np.sin(2.0 * np.pi * i / 28.0)
        shock = float(rng.normal(0.0004 + float(cycle), 0.017))
        price = max(50.0, price * (1.0 + shock))
        spread = price * float(rng.uniform(0.007, 0.019))
        highs.append(price + spread)
        lows.append(max(10.0, price - spread))
        closes.append(price)
        volumes.append(float(1_000_000.0 * rng.uniform(0.7, 1.5)))

    if num_bars >= 120:
        th, tl, tc, tv = _build_triangle_segment(
            rng=rng,
            base_price=closes[-1] if closes else price,
            direction="bullish" if bullish_triangle else "bearish",
            post_drift=0.002 if bullish_triangle else -0.002,
        )
        highs.extend(th)
        lows.extend(tl)
        closes.extend(tc)
        volumes.extend(tv)
        price = closes[-1]

    while len(closes) < num_bars:
        i = len(closes)
        cycle = -0.006 * np.sin(2.0 * np.pi * i / 30.0)
        shock = float(rng.normal(0.0003 + float(cycle), 0.016))
        price = max(50.0, price * (1.0 + shock))
        spread = price * float(rng.uniform(0.007, 0.018))
        highs.append(price + spread)
        lows.append(max(10.0, price - spread))
        closes.append(price)
        volumes.append(float(1_000_000.0 * rng.uniform(0.7, 1.5)))

    highs = highs[:num_bars]
    lows = lows[:num_bars]
    closes = closes[:num_bars]
    volumes = volumes[:num_bars]
    opens = [max(10.0, c * float(rng.uniform(0.992, 1.008))) for c in closes]
    rsis = _wilder_rsi(np.array(closes, dtype=np.float64), period=14)
    dates = _trading_dates(start_date, num_bars)
    return dates, opens, highs, lows, closes, volumes, rsis


def _run_in_memory(
    *,
    num_tickers: int,
    num_bars: int,
    seed: int,
) -> dict[str, Any]:
    from app.detectors import MarketBar, list_detectors

    rng = np.random.default_rng(seed)
    start_date = date(2020, 1, 2)
    gen_t0 = time.perf_counter()
    series: list[list[MarketBar]] = []
    for idx in range(num_tickers):
        dates, opens, highs, lows, closes, volumes, rsis = _generate_series(
            rng, num_bars=num_bars, start_date=start_date, bullish_triangle=(idx % 2 == 0)
        )
        bars = [
            MarketBar(
                date=d,
                open=o,
                high=h,
                low=lo,
                close=c,
                volume=v,
                indicators={"rsi_14": r} if r is not None else {},
            )
            for d, o, h, lo, c, v, r in zip(dates, opens, highs, lows, closes, volumes, rsis)
        ]
        series.append(bars)
    gen_sec = time.perf_counter() - gen_t0

    detectors = list_detectors()
    signals_by_detector: dict[str, int] = {d.id: 0 for d in detectors}
    scan_t0 = time.perf_counter()
    for bars in series:
        for detector in detectors:
            signals_by_detector[detector.id] += len(detector.scan(bars))
    scan_sec = time.perf_counter() - scan_t0

    return {
        "mode": "memory",
        "tickers": num_tickers,
        "bars_per_ticker": num_bars,
        "indicators_per_bar": 0,
        "price_rows": num_tickers * num_bars,
        "indicator_rows": 0,
        "generate_seconds": round(gen_sec, 3),
        "seed_seconds": 0.0,
        "scan_seconds": round(scan_sec, 3),
        "ms_per_ticker_scan": round((scan_sec * 1000.0) / max(1, num_tickers), 2),
        "signals_by_detector": signals_by_detector,
        "db_size_mb": None,
        "prices_size_mb": None,
        "indicators_size_mb": None,
        "peak_rss_mib": _peak_rss_mib(),
    }


def _run_with_db(
    *,
    database_url: str,
    num_tickers: int,
    num_bars: int,
    indicators_per_bar: int,
    seed: int,
) -> dict[str, Any]:
    import psycopg
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.detectors import list_detectors, stream_ticker_bars

    pg_dsn = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    rng = np.random.default_rng(seed)
    start_date = date(2020, 1, 2)
    specs = INDICATOR_SPECS[: max(0, indicators_per_bar)]

    gen_sec = 0.0
    seed_t0 = time.perf_counter()
    price_rows = 0
    indicator_rows = 0

    with psycopg.connect(pg_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM indexes WHERE code = 'BENCH'")
            cur.execute(
                "INSERT INTO indexes (code, name, yfinance_suffix, ticker_count, is_active) "
                "VALUES ('BENCH', 'Scale Benchmark Index', '', %s, true) RETURNING id",
                (num_tickers,),
            )
            index_row = cur.fetchone()
            assert index_row is not None
            index_id = int(index_row[0])

            ticker_ids: list[int] = []
            for idx in range(num_tickers):
                symbol = f"BNCH{idx + 1:04d}"
                cur.execute(
                    "INSERT INTO tickers (symbol, name, index_id, is_active) "
                    "VALUES (%s, %s, %s, true) RETURNING id",
                    (symbol, f"Benchmark {idx + 1}", index_id),
                )
                row = cur.fetchone()
                assert row is not None
                ticker_ids.append(int(row[0]))

        with conn.cursor() as cur:
            for idx, ticker_id in enumerate(ticker_ids):
                gen_t0 = time.perf_counter()
                dates, opens, highs, lows, closes, volumes, rsis = _generate_series(
                    rng,
                    num_bars=num_bars,
                    start_date=start_date,
                    bullish_triangle=(idx % 2 == 0),
                )
                gen_sec += time.perf_counter() - gen_t0

                with cur.copy(
                    "COPY prices (ticker_id, date, open, high, low, close, volume, adj_close) "
                    "FROM STDIN"
                ) as price_copy:
                    for d, o, h, lo, c, v in zip(dates, opens, highs, lows, closes, volumes):
                        price_copy.write_row((ticker_id, d, o, h, lo, c, int(v), c))
                        price_rows += 1

                if specs:
                    with cur.copy(
                        "COPY technical_indicators "
                        "(ticker_id, date, indicator_type, window_period, value, extra_data) "
                        "FROM STDIN"
                    ) as ind_copy:
                        for d, c, r in zip(dates, closes, rsis):
                            for ind_type, period in specs:
                                val = (r if r is not None else 50.0) if ind_type == "rsi" else c
                                ind_copy.write_row((ticker_id, d, ind_type, period, val, None))
                                indicator_rows += 1
        conn.commit()
    seed_sec = time.perf_counter() - seed_t0

    sa_url = (
        database_url
        if database_url.startswith("postgresql+psycopg://")
        else database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    )
    engine = create_engine(sa_url, pool_pre_ping=True)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    detectors = list_detectors()
    signals_by_detector: dict[str, int] = {d.id: 0 for d in detectors}
    scan_t0 = time.perf_counter()
    with session_factory() as db:
        for batch in stream_ticker_bars(db, index_code="BENCH", read_only=True):
            for detector in detectors:
                signals_by_detector[detector.id] += len(detector.scan(batch.bars))
    scan_sec = time.perf_counter() - scan_t0

    with psycopg.connect(pg_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT "
            "round(pg_database_size(current_database()) / 1048576.0, 2), "
            "round(pg_total_relation_size('prices') / 1048576.0, 2), "
            "round(pg_total_relation_size('technical_indicators') / 1048576.0, 2)"
        )
        sizes = cur.fetchone()
        assert sizes is not None
        db_mb, prices_mb, ind_mb = float(sizes[0]), float(sizes[1]), float(sizes[2])

    engine.dispose()

    return {
        "mode": "postgres",
        "tickers": num_tickers,
        "bars_per_ticker": num_bars,
        "indicators_per_bar": len(specs),
        "price_rows": price_rows,
        "indicator_rows": indicator_rows,
        "generate_seconds": round(gen_sec, 3),
        "seed_seconds": round(seed_sec, 3),
        "scan_seconds": round(scan_sec, 3),
        "ms_per_ticker_scan": round((scan_sec * 1000.0) / max(1, num_tickers), 2),
        "signals_by_detector": signals_by_detector,
        "db_size_mb": db_mb,
        "prices_size_mb": prices_mb,
        "indicators_size_mb": ind_mb,
        "peak_rss_mib": _peak_rss_mib(),
    }


def _format_markdown(metrics: dict[str, Any]) -> str:
    lines = [
        "### StockHub Scale Benchmark",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Mode | `{metrics['mode']}` |",
        f"| Tickers x Bars | {metrics['tickers']} x {metrics['bars_per_ticker']} |",
        f"| Price rows | {metrics['price_rows']:,} |",
        f"| Indicator rows ({metrics['indicators_per_bar']}/bar) | {metrics['indicator_rows']:,} |",
        f"| Seed wall time (s) | {metrics['seed_seconds']} |",
        f"| Streaming detector scan (s) | {metrics['scan_seconds']} |",
        f"| Scan latency (ms/ticker) | {metrics['ms_per_ticker_scan']} |",
        f"| Signals detected | `{json.dumps(metrics['signals_by_detector'], sort_keys=True)}` |",
        f"| Peak RSS (MiB) | {metrics['peak_rss_mib']} |",
    ]
    if metrics["db_size_mb"] is not None:
        lines.extend(
            [
                f"| Database size (MB) | {metrics['db_size_mb']} |",
                f"| `prices` relation (MB) | {metrics['prices_size_mb']} |",
                f"| `technical_indicators` relation (MB) | {metrics['indicators_size_mb']} |",
            ]
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a synthetic StockHub scale benchmark.")
    parser.add_argument("--tickers", type=int, default=50, help="Number of synthetic tickers")
    parser.add_argument("--bars", type=int, default=1000, help="Daily bars per ticker")
    parser.add_argument(
        "--indicators-per-bar",
        type=int,
        default=18,
        help="Indicator rows per bar to seed (0-18)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed")
    parser.add_argument("--database-url", default="", help="Override DATABASE_URL")
    parser.add_argument(
        "--skip-db",
        action="store_true",
        help="Run in-memory synthetic detector scan without PostgreSQL",
    )
    parser.add_argument("--json-out", default="", help="Write JSON metrics to this file")
    parser.add_argument("--markdown-out", default="", help="Write Markdown table to this file")
    args = parser.parse_args()

    if args.skip_db:
        os.environ.setdefault(
            "DATABASE_URL", "postgresql+psycopg://bench:bench@localhost:5432/bench"
        )
        metrics = _run_in_memory(
            num_tickers=args.tickers,
            num_bars=args.bars,
            seed=args.seed,
        )
    else:
        db_url = (
            args.database_url
            or os.environ.get("DATABASE_URL")
            or os.environ.get("TEST_DATABASE_URL")
        )
        if not db_url:
            raise SystemExit(
                "DATABASE_URL or TEST_DATABASE_URL is required unless --skip-db is set"
            )
        os.environ.setdefault("DATABASE_URL", db_url)
        metrics = _run_with_db(
            database_url=db_url,
            num_tickers=args.tickers,
            num_bars=args.bars,
            indicators_per_bar=args.indicators_per_bar,
            seed=args.seed,
        )

    md = _format_markdown(metrics)
    print(md, end="")

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    if args.markdown_out:
        Path(args.markdown_out).write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
