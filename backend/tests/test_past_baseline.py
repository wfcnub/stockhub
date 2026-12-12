"""Past-only random-entry baseline for the edge gate (#302).

The baseline of a signal on day D may use no bar dated on or after D. These tests prove it by
changing every close from D on and checking that the baseline does not move, both on the pure
``PastBaseline`` and through the database (``compute_past_baselines`` and the stats rebuild).
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.models import DailyPrice, Index, Ticker
from app.models.signal import SignalBucketStats, SignalEvent, SignalOutcome
from app.signals.stats import (
    BASELINE_MIN_RETURNS,
    BASELINE_WINDOW_BARS,
    PastBaseline,
    _aggregate_group,
    _OutcomeRow,
    compute_past_baselines,
    rebuild_bucket_stats,
    signed_baseline,
)

D0 = date(2022, 1, 3)


def skewed_closes(n: int, seed: int = 0) -> tuple[list[date], np.ndarray]:
    """Right-skewed random walk: rare +35% jumps, drift set so simple returns average ~0.

    The H-bar returns' median sits well below their mean, like IDX small caps (BUMI, ANTM).
    """
    rng = np.random.default_rng(seed)
    days, _ = bars(n)
    sigma, p_jump, jump = 0.03, 0.01, np.log(1.35)
    # E[exp(log-return)] = 1 -> no drift in simple returns.
    mu = -0.5 * sigma**2 - np.log(1.0 + p_jump * (np.exp(jump) - 1.0))
    logret = rng.normal(mu, sigma, n) + jump * (rng.random(n) < p_jump)
    return days, 100.0 * np.exp(np.cumsum(logret))


def bars(n: int, seed: int = 0) -> tuple[list[date], np.ndarray]:
    """``n`` weekday bars of a random walk (weekends skipped, like a real exchange)."""
    rng = np.random.default_rng(seed)
    days: list[date] = []
    d = D0
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))
    return days, closes


def expected(closes: np.ndarray, last: int, h: int) -> float | None:
    """Reference: mean of the h-bar returns ending at bars <= ``last``, window-capped."""
    ends = np.arange(h, last + 1)[-BASELINE_WINDOW_BARS:]
    if len(ends) < BASELINE_MIN_RETURNS:
        return None
    rets = (closes[ends] - closes[ends - h]) / closes[ends - h] * 100.0
    return float(np.mean(rets))


def build(days: list[date], closes: np.ndarray, horizons=(5, 20)) -> PastBaseline:
    b = PastBaseline()
    b.add_ticker(1, days, list(closes), list(horizons))
    return b


@pytest.mark.parametrize("h", [5, 20, 60])
@pytest.mark.parametrize("sig", [100, 400, 700, 1199])
def test_baseline_ignores_every_bar_on_or_after_the_signal_date(h: int, sig: int) -> None:
    days, closes = bars(1200)
    before = build(days, closes, [h]).get(1, h, days[sig])

    future = closes.copy()
    future[sig:] *= np.linspace(5.0, 0.01, len(future) - sig)  # wreck the signal bar and later
    after = build(days, future, [h]).get(1, h, days[sig])
    assert before == after

    want = expected(closes, sig - 1, h)
    if want is None:
        assert before is None
    else:
        assert before == pytest.approx(want, rel=1e-6)


def test_a_signal_on_a_non_trading_day_uses_the_bars_before_it() -> None:
    days, closes = bars(300)
    b = build(days, closes)
    friday = next(i for i in range(200, 300) if days[i].weekday() == 4)
    saturday = days[friday] + timedelta(days=1)
    # Saturday: Friday's bar is before the signal date, so it counts (Monday's does not).
    assert b.get(1, 20, saturday) == pytest.approx(expected(closes, friday, 20), rel=1e-6)
    assert b.get(1, 20, days[friday]) == pytest.approx(expected(closes, friday - 1, 20), rel=1e-6)


def test_too_little_history_gives_no_baseline() -> None:
    days, closes = bars(200)
    b = build(days, closes)
    first_ok = 20 + BASELINE_MIN_RETURNS  # returns ending at bars 20..first_ok-1 before signal
    assert b.get(1, 20, days[first_ok - 1]) is None
    assert b.get(1, 20, days[first_ok]) is not None
    assert b.get(1, 20, D0) is None  # nothing before the first bar
    assert b.get(1, 60, days[150]) is None  # horizon never indexed
    assert b.get(2, 20, days[150]) is None  # unknown ticker


def test_only_the_last_window_of_returns_counts() -> None:
    days, closes = bars(BASELINE_WINDOW_BARS + 400)
    early = closes.copy()
    early[:300] *= 50.0  # a regime far outside the window ending before the last bar
    sig = len(closes) - 1
    assert sig - 1 - 5 - 300 > BASELINE_WINDOW_BARS  # bars 0..304 feed no return in the window
    assert build(days, closes).get(1, 5, days[sig]) == build(days, early).get(1, 5, days[sig])


def test_baseline_is_the_mean_not_the_median_of_skewed_returns() -> None:
    days, closes = skewed_closes(600, seed=3)
    rets = (closes[20:500] - closes[:480]) / closes[:480] * 100.0
    window = rets[-BASELINE_WINDOW_BARS:]
    got = build(days, closes, [20]).get(1, 20, days[500])
    assert got == pytest.approx(float(np.mean(window)), rel=1e-5)
    assert float(np.mean(window)) - float(np.median(window)) > 1.0  # the skew is real


def test_bearish_signals_negate_and_both_pay_the_fee() -> None:
    days, closes = bars(400)
    b = build(days, closes)
    raw = b.get(1, 20, days[300])
    assert raw is not None
    assert signed_baseline(b, 1, 20, days[300], "bullish", 40.0) == pytest.approx(raw - 0.4)
    assert signed_baseline(b, 1, 20, days[300], "bearish", 40.0) == pytest.approx(-raw - 0.4)
    assert signed_baseline(b, 1, 20, D0, "bullish", 40.0) is None


def _row(
    tid: int, d: date, exit_ret: float, h: int = 20, direction: str = "bullish"
) -> _OutcomeRow:
    return _OutcomeRow(
        ticker_id=tid,
        symbol=f"T{tid}",
        index_code="JCI",
        detector_id="divergence",
        detector_version="1.0.0",
        signal_date=d,
        direction=direction,
        sub_type="regular",
        context={},
        bucket={},
        horizon_bars=h,
        status="hit",
        exit_return_pct=exit_ret,
        fee_bps=0.0,
        mfe_pct=None,
        mae_pct=None,
    )


def test_signals_without_a_baseline_only_drop_out_of_the_excess() -> None:
    days, closes = bars(600)
    b = build(days, closes)
    early = [_row(1, days[10 + i], 50.0) for i in range(10)]  # no baseline yet
    late = [_row(1, days[300 + 7 * i], 2.0) for i in range(40)]
    agg = _aggregate_group(early + late, b, n_bootstrap=200, rng=np.random.default_rng(0))
    assert agg["n"] == 50
    assert agg["expectancy_pct"] == pytest.approx((10 * 50.0 + 40 * 2.0) / 50)
    bases = [b.get(1, 20, r.signal_date) for r in late]
    assert agg["baseline_excess_pct"] == pytest.approx(2.0 - float(np.mean(bases)))  # type: ignore[arg-type]
    lo, hi = agg["baseline_excess_ci_low"], agg["baseline_excess_ci_high"]
    assert lo is not None and hi is not None and lo <= agg["baseline_excess_pct"] <= hi

    none = _aggregate_group(early, b, n_bootstrap=200, rng=np.random.default_rng(0))
    assert none["baseline_excess_pct"] is None and none["baseline_excess_ci_low"] is None


class _MedianBaseline:
    """Control only: the rejected v1.19.0 rule (rolling median), to show the placebo bites."""

    def __init__(self) -> None:
        self._dates: dict[int, list[date]] = {}
        self._vals: dict[tuple[int, int], np.ndarray] = {}

    def add_ticker(self, tid: int, days: list[date], closes: np.ndarray, h: int) -> None:
        self._dates[tid] = days
        rets = (closes[h:] - closes[:-h]) / closes[:-h] * 100.0
        med = np.full(len(closes), np.nan)
        med[h:] = (
            pd.Series(rets)
            .rolling(BASELINE_WINDOW_BARS, min_periods=BASELINE_MIN_RETURNS)
            .median()
            .to_numpy()
        )
        self._vals[(tid, h)] = med

    def get(self, tid: int, h: int, d: date) -> float | None:
        last = bisect_left(self._dates[tid], d) - 1
        v = self._vals[(tid, h)][last]
        return None if last < 0 or np.isnan(v) else float(v)


def _placebo(direction: str) -> tuple[list[_OutcomeRow], PastBaseline, _MedianBaseline]:
    """Random entry dates on skewed tickers, scored like real signals (fee 0)."""
    h, n_tickers, n_bars, per_ticker = 20, 40, 1500, 60
    rng = np.random.default_rng(11 if direction == "bullish" else 12)
    mean_b, med_b = PastBaseline(), _MedianBaseline()
    rows: list[_OutcomeRow] = []
    for tid in range(n_tickers):
        days, closes = skewed_closes(n_bars, seed=1000 + tid)
        mean_b.add_ticker(tid, days, list(closes), [h])
        med_b.add_ticker(tid, days, closes, h)
        for i in rng.choice(np.arange(h + BASELINE_MIN_RETURNS, n_bars - h), per_ticker, False):
            ret = (closes[i + h] - closes[i]) / closes[i] * 100.0
            rows.append(_row(tid, days[i], ret if direction == "bullish" else -ret, h, direction))
    return rows, mean_b, med_b


@pytest.mark.parametrize("direction", ["bullish", "bearish"])
def test_placebo_random_entries_show_no_edge(direction: str) -> None:
    """Random entries must score excess ~0 with a CI that straddles 0, long and short.

    The series are right-skewed (mean - median of the 20-bar returns is several pp), so the
    old median baseline fails this test: longs get a positive edge and shorts a negative one.
    """
    rows, mean_b, med_b = _placebo(direction)
    agg = _aggregate_group(rows, mean_b, n_bootstrap=500, rng=np.random.default_rng(0))
    exc, lo, hi = (
        agg["baseline_excess_pct"],
        agg["baseline_excess_ci_low"],
        agg["baseline_excess_ci_high"],
    )
    assert exc is not None and lo is not None and hi is not None
    assert lo < 0.0 < hi
    assert abs(exc) < 1.0

    # Control: the median rule on the same entries shows a fake edge (long) / fake loss (short).
    bad = _aggregate_group(rows, med_b, n_bootstrap=500, rng=np.random.default_rng(0))  # type: ignore[arg-type]
    if direction == "bullish":
        assert bad["baseline_excess_ci_low"] > 0.0  # type: ignore[operator]
    else:
        assert bad["baseline_excess_ci_high"] < 0.0  # type: ignore[operator]


# --- through the database --------------------------------------------------------------------


@pytest.fixture()
def db_session(migrated_url: str) -> Iterator[Session]:
    engine = create_engine(migrated_url)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def seed(db: Session, n_tickers: int = 3, n_bars: int = 500) -> tuple[list[int], list[date]]:
    idx = Index(code="JCI", name="Jakarta")
    db.add(idx)
    db.flush()
    ids: list[int] = []
    days: list[date] = []
    for k in range(n_tickers):
        t = Ticker(symbol=f"T{k}", index_id=idx.id)
        db.add(t)
        db.flush()
        days, closes = bars(n_bars, seed=k)
        db.add_all(DailyPrice(ticker_id=t.id, date=d, close=float(c)) for d, c in zip(days, closes))
        ids.append(t.id)
    db.commit()
    return ids, days


def wreck_from(db: Session, day: date) -> None:
    """Change every close dated on or after ``day``."""
    db.execute(
        update(DailyPrice).where(DailyPrice.date >= day).values(close=DailyPrice.close * 3 + 7)
    )
    db.commit()


def test_db_baseline_does_not_change_when_later_bars_do(db_session: Session) -> None:
    ids, days = seed(db_session)
    sig = days[300]
    before = compute_past_baselines(db_session, ids, [5, 20])
    want = {(t, h): before.get(t, h, sig) for t in ids for h in (5, 20)}
    assert all(v is not None for v in want.values())

    wreck_from(db_session, sig)
    after = compute_past_baselines(db_session, ids, [5, 20])
    assert {(t, h): after.get(t, h, sig) for t in ids for h in (5, 20)} == want
    assert after.get(ids[0], 20, days[400]) != before.get(ids[0], 20, days[400])  # sanity


def test_rebuild_edge_stats_do_not_see_bars_after_each_signal(db_session: Session) -> None:
    ids, days = seed(db_session)
    sig_days = [days[250 + 5 * k] for k in range(40)]
    for k, d in enumerate(sig_days):
        e = SignalEvent(
            ticker_id=ids[k % len(ids)],
            detector_id="divergence",
            detector_version="1.0.0",
            params_hash="p",
            dedup_key=f"e{k}",
            signal_date=d,
            direction="bullish" if k % 3 else "bearish",
            sub_type="regular",
            entry_price=1.0,
            geometry={},
            context={},
            bucket={},
        )
        db_session.add(e)
        db_session.flush()
        db_session.add(
            SignalOutcome(
                event_id=e.id,
                horizon_bars=20,
                status="hit" if k % 2 else "miss",
                exit_return_pct=float(k % 7 - 3),
                fee_bps=40.0,
            )
        )
    db_session.commit()

    def excess() -> tuple[float | None, float | None, float | None]:
        rebuild_bucket_stats(db_session, detector_ids=["divergence"], n_bootstrap=100)
        db_session.commit()
        row = db_session.scalars(
            select(SignalBucketStats).where(
                SignalBucketStats.bucket_hash == "all", SignalBucketStats.scope == "ALL"
            )
        ).one()
        return row.baseline_excess_pct, row.baseline_excess_ci_low, row.baseline_excess_ci_high

    before = excess()
    assert before[0] is not None
    # Every bar on or after the newest signal date: no signal may see any of them. (Bars between
    # two signals rightly feed the later one, so the per-signal checks above wreck per date.)
    wreck_from(db_session, sig_days[-1])
    assert excess() == before


# --- bootstrap memory (#302) -----------------------------------------------------------------


def _boot(**kw):
    from app.evaluation.evaluator import _cluster_bootstrap

    rng = np.random.default_rng(5)
    n = 3000
    data = np.random.default_rng(9)
    sig = data.normal(1.0, 5.0, n)
    hits = (sig > 0).astype(np.float64)
    base = kw.pop("base", data.normal(0.2, 1.0, n))
    out = _cluster_bootstrap(
        cluster_keys=[i % 1700 for i in range(n)],
        sig_rets=sig,
        sig_hits=hits,
        base_rets=base,
        base_hits=np.zeros(n),
        n_bootstrap=500,
        rng=rng,
    )
    return out, rng.random()


def test_chunked_bootstrap_gives_the_same_cis_and_rng_state(monkeypatch) -> None:
    import app.evaluation.evaluator as ev

    whole = _boot()  # 500 x 1700 fits in one chunk
    monkeypatch.setattr(ev, "_BOOTSTRAP_CHUNK_CELLS", 1700 * 7)  # 72 chunks of 7 resamples
    assert _boot() == whole


def test_bootstrap_excess_skips_signals_without_a_baseline() -> None:
    base = np.random.default_rng(3).normal(0.2, 1.0, 3000)
    base[::4] = np.nan
    (n_c, ret_ci, hit_ci, exc_ci, _), _ = _boot(base=base)
    (_, ret_ci_full, hit_ci_full, exc_full, _), _ = _boot()
    assert n_c == 1700
    assert (ret_ci, hit_ci) == (ret_ci_full, hit_ci_full)  # signal CIs use every signal
    assert exc_ci is not None and exc_ci != exc_full
    assert exc_ci[0] < exc_ci[1]
