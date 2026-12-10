"""Tests for persisted signal events, v0.2 outcome grading, backfill, and post-sync hook (#132)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.detectors import MarketBar
from app.evaluation.synthetic import generate_synthetic_dataset
from app.models.index import Index
from app.models.indicator import TechnicalIndicator
from app.models.price import DailyPrice
from app.models.signal import SignalBucketStats, SignalEvent, SignalOutcome
from app.models.ticker import Ticker
from app.signals import (
    ALL_BUCKET_HASH,
    SCOPE_ALL,
    backfill_signals,
    grade_signal_horizon,
    run_incremental_signal_update,
)
from app.signals.__main__ import build_parser as build_signals_parser


def _bar(day_offset: int, *, high: float, low: float, close: float) -> MarketBar:
    return MarketBar(
        date=date(2025, 1, 2) + timedelta(days=day_offset),
        open=close,
        high=high,
        low=low,
        close=close,
        volume=100_000.0,
    )


def test_grade_bullish_hit_miss_and_wick_non_invalidation() -> None:
    # Entry at bar 0 close=100, invalidation=95, target=106, fee=40 bps (0.40%)
    bars = [
        _bar(0, high=101, low=99, close=100),
        # Wick dips to 93 (below 95) but closes at 98 -> NOT invalidated; MAE = -7%
        _bar(1, high=101, low=93, close=98),
        _bar(2, high=104, low=98, close=102),
        _bar(3, high=107, low=101, close=105),  # hits target 106 intrabar; MFE = +7%
        _bar(4, high=106, low=102, close=104),
        _bar(5, high=105, low=101, close=103),  # +3.0% raw -> +2.6% net
    ]
    out = grade_signal_horizon(
        bars=bars,
        signal_index=0,
        direction="bullish",
        entry_price=100.0,
        invalidation_level=95.0,
        target_level=106.0,
        horizon_bars=5,
        fee_bps=40.0,
    )
    assert out.status == "hit"
    assert out.raw_return_pct == pytest.approx(3.0)
    assert out.net_return_pct == pytest.approx(2.6)
    assert out.exit_return_pct == pytest.approx(2.6)
    assert out.exit_bar == 5
    assert out.bars_to_invalidation is None
    assert out.mfe_pct == pytest.approx(7.0)
    assert out.mae_pct == pytest.approx(-7.0)
    assert out.target_hit is True
    assert out.bars_to_target == 3
    assert out.resolved_at is not None

    # Small positive raw (+0.20%) turns negative after 40 bps fee (-0.20%) -> miss
    flat_bars = [
        _bar(0, high=101, low=99, close=100),
        _bar(1, high=101, low=99, close=100.2),
    ]
    miss = grade_signal_horizon(
        bars=flat_bars,
        signal_index=0,
        direction="bullish",
        entry_price=100.0,
        invalidation_level=95.0,
        target_level=None,
        horizon_bars=1,
        fee_bps=40.0,
    )
    assert miss.status == "miss"
    assert miss.raw_return_pct == pytest.approx(0.2)
    assert miss.net_return_pct == pytest.approx(-0.2)
    assert miss.exit_return_pct == pytest.approx(-0.2)
    assert miss.exit_bar == 1


def test_grade_invalidated_books_invalidation_bar_close_net_of_fee() -> None:
    """SIGNAL_HISTORY.md v0.2: exit_return_pct = invalidation-bar close net of fee."""
    bars = [
        _bar(0, high=101, low=99, close=100),
        _bar(1, high=100, low=96, close=97),
        # Gaps and closes at 92 (< invalidation 95) -> exit_raw = -8.0%, exit_net = -8.4%
        _bar(2, high=96, low=91, close=92),
        # Later recovers to 110 by bar 5 (kept only in research net_return_pct = +9.6%)
        _bar(3, high=102, low=92, close=100),
        _bar(4, high=108, low=100, close=106),
        _bar(5, high=112, low=105, close=110),
    ]
    out = grade_signal_horizon(
        bars=bars,
        signal_index=0,
        direction="bullish",
        entry_price=100.0,
        invalidation_level=95.0,
        target_level=None,
        horizon_bars=5,
        fee_bps=40.0,
    )
    assert out.status == "invalidated"
    assert out.bars_to_invalidation == 2
    assert out.exit_bar == 2
    assert out.exit_return_pct == pytest.approx(-8.4)
    assert out.raw_return_pct == pytest.approx(10.0)
    assert out.net_return_pct == pytest.approx(9.6)

    # Early invalidation before horizon H=20 elapses is already resolved
    early = grade_signal_horizon(
        bars=bars[:4],
        signal_index=0,
        direction="bullish",
        entry_price=100.0,
        invalidation_level=95.0,
        target_level=None,
        horizon_bars=20,
        fee_bps=40.0,
    )
    assert early.status == "invalidated"
    assert early.exit_bar == 2
    assert early.exit_return_pct == pytest.approx(-8.4)
    assert early.raw_return_pct is None
    assert early.net_return_pct is None


def test_grade_bearish_directional_invalidation_and_pending() -> None:
    # Bearish entry=100, invalidation=105 (close > 105 invalidates)
    bear_win = [
        _bar(0, high=101, low=99, close=100),
        # Wick spikes to 107 (> 105) but closes at 104 -> NOT invalidated; MAE = -7%
        _bar(1, high=107, low=98, close=104),
        # Drops to 90 -> +10% raw, +9.6% net; MFE = +12% (low=88)
        _bar(2, high=100, low=88, close=90),
    ]
    hit = grade_signal_horizon(
        bars=bear_win,
        signal_index=0,
        direction="bearish",
        entry_price=100.0,
        invalidation_level=105.0,
        target_level=90.0,
        horizon_bars=2,
        fee_bps=40.0,
    )
    assert hit.status == "hit"
    assert hit.exit_return_pct == pytest.approx(9.6)
    assert hit.mfe_pct == pytest.approx(12.0)
    assert hit.mae_pct == pytest.approx(-7.0)
    assert hit.target_hit is True
    assert hit.bars_to_target == 2

    # Pending when H=5 > available=2 and not invalidated
    pend = grade_signal_horizon(
        bars=bear_win,
        signal_index=0,
        direction="bearish",
        entry_price=100.0,
        invalidation_level=105.0,
        target_level=None,
        horizon_bars=5,
        fee_bps=40.0,
    )
    assert pend.status == "pending"
    assert pend.exit_return_pct is None
    assert pend.resolved_at is None

    # Bearish close above 105 invalidates
    bear_inv = [
        _bar(0, high=101, low=99, close=100),
        _bar(1, high=109, low=100, close=108),  # -8% raw, -8.4% net
    ]
    inv = grade_signal_horizon(
        bars=bear_inv,
        signal_index=0,
        direction="bearish",
        entry_price=100.0,
        invalidation_level=105.0,
        target_level=None,
        horizon_bars=5,
        fee_bps=40.0,
    )
    assert inv.status == "invalidated"
    assert inv.exit_bar == 1
    assert inv.exit_return_pct == pytest.approx(-8.4)


def test_backfill_idempotency_incremental_update_and_bucket_stats(migrated_url: str) -> None:
    """End-to-end PostgreSQL test: backfill, idempotency, pending->resolved, bucket stats."""
    engine = create_engine(migrated_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    dataset = generate_synthetic_dataset(num_tickers=3, seed=42)

    try:
        # Seed first N-10 bars for each synthetic ticker so recent signals start pending at H=20/60
        held_back: dict[int, list] = {}
        with session_factory() as db:
            idx = Index(code="JCI", name="IDX Composite", yfinance_suffix=".JK", is_active=True)
            db.add(idx)
            db.flush()

            for sym, eval_bars in dataset.items():
                ticker = Ticker(symbol=sym, name=sym, index_id=idx.id, is_active=True)
                db.add(ticker)
                db.flush()

                split = len(eval_bars) - 10
                held_back[ticker.id] = list(eval_bars[split:])
                for b in eval_bars[:split]:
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

        # 1. Backfill
        first = backfill_signals(
            session_factory,
            index_code="JCI",
            chunk_size=2,
            n_bootstrap=100,
            seed=42,
        )
        assert first.tickers_processed == 3
        assert first.events_inserted > 0
        assert first.outcomes_inserted == first.events_inserted * 4  # horizons 5,10,20,60
        assert first.bucket_rows_rebuilt > 0
        with session_factory() as db:
            # #140: every outcome records the cost profile it was graded with.
            profiles = db.execute(
                select(SignalOutcome.fee_profile, SignalOutcome.fee_bps).distinct()
            ).all()
            assert [tuple(p) for p in profiles] == [("idx", 40.0)]

        # 2. Idempotent re-run inserts 0 duplicates
        second = backfill_signals(
            session_factory,
            index_code="JCI",
            chunk_size=2,
            n_bootstrap=100,
            seed=42,
        )
        assert second.events_inserted == 0
        assert second.outcomes_inserted == 0

        # 2b. A non-default version backfills side by side (#187) without touching v1.0.0
        v11 = backfill_signals(
            session_factory,
            index_code="JCI",
            detector_ids=["divergence@1.1.0"],
            chunk_size=2,
            n_bootstrap=100,
            seed=42,
        )
        assert v11.events_inserted > 0
        with session_factory() as db:
            versions = dict(
                db.execute(
                    select(SignalEvent.detector_version, func.count(SignalEvent.id))
                    .where(SignalEvent.detector_id == "divergence")
                    .group_by(SignalEvent.detector_version)
                ).all()
            )
            assert versions["1.1.0"] == v11.events_inserted
            assert versions["1.0.0"] > 0
            v11_stats = db.execute(
                select(func.count())
                .select_from(SignalBucketStats)
                .where(
                    SignalBucketStats.detector_id == "divergence",
                    SignalBucketStats.detector_version == "1.1.0",
                )
            ).scalar_one()
            assert v11_stats > 0

        with session_factory() as db:
            event_count_before = db.execute(select(func.count(SignalEvent.id))).scalar_one()
            pending_before = db.execute(
                select(func.count()).where(SignalOutcome.status == "pending")
            ).scalar_one()

            # Check bucket stats invariants for ALL + JCI rollups
            rollups = (
                db.execute(
                    select(SignalBucketStats).where(
                        SignalBucketStats.bucket_hash == ALL_BUCKET_HASH,
                        SignalBucketStats.scope == SCOPE_ALL,
                    )
                )
                .scalars()
                .all()
            )
            assert len(rollups) > 0
            for row in rollups:
                assert row.n == row.hits + row.misses + row.invalidated
                assert row.low_sample == (row.n < 30)
                if row.n > 0:
                    assert row.win_rate == pytest.approx(row.hits / row.n)
                    assert row.invalidation_rate == pytest.approx(row.invalidated / row.n)
                    assert row.ci_low is not None and row.ci_high is not None
                    assert row.ci_low <= row.ci_high

        # 3. Append the remaining 10 bars and run incremental post-sync update
        with session_factory() as db:
            for tid, more_bars in held_back.items():
                for b in more_bars:
                    db.add(
                        DailyPrice(
                            ticker_id=tid,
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
                                ticker_id=tid,
                                date=b.date,
                                indicator_type="rsi",
                                window_period=14,
                                value=b.rsi,
                            )
                        )
            db.commit()

        inc = run_incremental_signal_update(
            session_factory,
            index_code="JCI",
            extra_bars=12,
            n_bootstrap=100,
            seed=42,
        )
        assert inc.tickers_processed == 3
        with session_factory() as db:
            event_count_after = db.execute(select(func.count(SignalEvent.id))).scalar_one()
            assert event_count_after >= event_count_before
            if pending_before > 0:
                pending_after = db.execute(
                    select(func.count()).where(SignalOutcome.status == "pending")
                ).scalar_one()
                assert pending_after <= pending_before or event_count_after > event_count_before
            missing = db.execute(
                select(func.count()).where(SignalOutcome.fee_profile.is_(None))
            ).scalar_one()
            assert missing == 0
    finally:
        engine.dispose()


def test_signals_cli_parser_and_sync_hook_flag() -> None:
    parser = build_signals_parser()
    bf = parser.parse_args(["backfill", "--index", "JCI", "--chunk-size", "10"])
    assert bf.command == "backfill"
    assert bf.index_code == "JCI"
    assert bf.chunk_size == 10

    upd = parser.parse_args(["update", "--index", "JCI", "--extra-bars", "5"])
    assert upd.command == "update"
    assert upd.extra_bars == 5

    reb = parser.parse_args(["rebuild-stats", "--seed", "7"])
    assert reb.command == "rebuild-stats"
    assert reb.seed == 7

    from app.sync.__main__ import build_parser as build_sync_parser

    sync_args = build_sync_parser().parse_args(["run", "--index", "JCI", "--skip-signals"])
    assert sync_args.skip_signals is True
