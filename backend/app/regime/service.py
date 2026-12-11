"""Compute, store and validate market regimes (#144).

The index level comes from the macro series of the index (``INDEX_SERIES``, synced by
``python -m app.macro sync``). Breadth is the share of the index's active members whose close
is above their own 50-day mean, from ``prices``. Today's membership is used for the whole
history, so early breadth carries a survivorship bias; the validation report says so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.detectors.base import DEFAULT_HORIZON
from app.macro.series import INDEX_LEVEL_SERIES
from app.models.index import Index
from app.models.macro import MacroObservation, MacroSeries
from app.models.regime import REGIME_STATES, MarketRegime
from app.models.signal import SignalEvent, SignalOutcome
from app.models.ticker import Ticker
from app.regime.classifier import (
    CURRENT_VERSION,
    REGIME_PARAMS,
    RegimeDay,
    classify,
    flips_per_year,
)
from app.regime.report import SignalExcess, episodes, regime_cells
from app.signals.stats import (
    _compute_ticker_baseline_means,
    extract_strategy_id,
)

# Index code -> macro series code of its level.
INDEX_SERIES: dict[str, str] = INDEX_LEVEL_SERIES

# Fewer members with a 50-day mean than this on a day -> breadth is unknown that day.
BREADTH_MIN_MEMBERS = 20

# Validation gates from the #144 spec.
MIN_STATE_SHARE = 0.05
MAX_STATE_SHARE = 0.60
MAX_FLIPS_PER_YEAR = 12.0


class RegimeError(ValueError):
    pass


def get_index(db: Session, index_code: str) -> Index:
    code = index_code.strip().upper()
    index = db.scalar(select(Index).where(Index.code == code))
    if index is None:
        if code in INDEX_SERIES:
            raise RegimeError(
                f"index {code} is not onboarded yet (no index row); regimes need its members synced"
            )
        raise RegimeError(f"unknown index {code}")
    if code not in INDEX_SERIES:
        raise RegimeError(f"no regime series for index {code}; known: {sorted(INDEX_SERIES)}")
    return index


def load_closes(db: Session, index_code: str) -> pd.Series:
    series_code = INDEX_SERIES[index_code.strip().upper()]
    rows = db.execute(
        select(MacroObservation.date, MacroObservation.value)
        .join(MacroSeries, MacroSeries.id == MacroObservation.series_id)
        .where(MacroSeries.code == series_code)
        .order_by(MacroObservation.date)
    ).all()
    return pd.Series([float(v) for _, v in rows], index=[d for d, _ in rows], dtype=float)


_BREADTH_SQL = text(
    """
    WITH members AS (
        SELECT ticker_id FROM index_tickers WHERE index_id = :index_id AND is_active
    ),
    w AS (
        SELECT p.date, p.close,
               AVG(p.close) OVER win AS sma,
               COUNT(*) OVER win AS n
        FROM prices p JOIN members m ON m.ticker_id = p.ticker_id
        WHERE p.close IS NOT NULL AND p.close > 0
        WINDOW win AS (PARTITION BY p.ticker_id ORDER BY p.date
                       ROWS BETWEEN :span PRECEDING AND CURRENT ROW)
    )
    SELECT date, AVG(CASE WHEN close > sma THEN 1.0 ELSE 0.0 END) AS share, COUNT(*) AS members
    FROM w WHERE n = :window
    GROUP BY date
    """
)


def load_breadth(db: Session, index_id: int, window: int = 50) -> dict[date, float]:
    rows = db.execute(
        _BREADTH_SQL, {"index_id": index_id, "span": window - 1, "window": window}
    ).all()
    return {d: float(share) for d, share, n in rows if int(n) >= BREADTH_MIN_MEMBERS}


def compute(db: Session, index_code: str, version: str = CURRENT_VERSION) -> list[RegimeDay]:
    """Classify the full history of one index and upsert it under ``version``."""
    if version not in REGIME_PARAMS:
        raise RegimeError(f"unknown regime_version {version}; known: {sorted(REGIME_PARAMS)}")
    index = get_index(db, index_code)
    closes = load_closes(db, index.code)
    if closes.empty:
        raise RegimeError(
            f"no {INDEX_SERIES[index.code]} observations; run python -m app.macro sync first"
        )
    days = classify(
        closes, load_breadth(db, index.id, REGIME_PARAMS[version].sma_mid), REGIME_PARAMS[version]
    )
    rows = [{**asdict(d), "index_id": index.id, "regime_version": version} for d in days]
    for start in range(0, len(rows), 1000):
        chunk = rows[start : start + 1000]
        stmt = insert(MarketRegime).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=["index_id", "date", "regime_version"],
            set_={
                c: stmt.excluded[c]
                for c in (
                    "raw_state",
                    "state",
                    "close",
                    "sma200",
                    "sma50_slope",
                    "vol_pct",
                    "breadth",
                )
            },
        )
        db.execute(stmt)
    db.commit()
    return days


def stored(
    db: Session, index_id: int, version: str, start: date | None = None, end: date | None = None
) -> list[MarketRegime]:
    q = select(MarketRegime).where(
        MarketRegime.index_id == index_id, MarketRegime.regime_version == version
    )
    if start:
        q = q.where(MarketRegime.date >= start)
    if end:
        q = q.where(MarketRegime.date <= end)
    return list(db.scalars(q.order_by(MarketRegime.date)))


def _distribution(rows: Sequence[MarketRegime]) -> dict[str, float]:
    tagged = [r.state for r in rows if r.state is not None]
    return {s: (tagged.count(s) / len(tagged) if tagged else 0.0) for s in REGIME_STATES}


def _signal_excess(db: Session, index: Index, horizon: int) -> list[SignalExcess]:
    """Closed signals of the index with their net return minus the random-entry baseline."""
    raw = db.execute(
        select(
            SignalEvent.ticker_id,
            SignalEvent.detector_id,
            SignalEvent.signal_date,
            SignalEvent.direction,
            SignalEvent.sub_type,
            SignalEvent.context,
            SignalOutcome.status,
            SignalOutcome.exit_return_pct,
            SignalOutcome.fee_bps,
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .where(Ticker.index_id == index.id, SignalOutcome.horizon_bars == horizon)
    ).all()
    closed = [r for r in raw if r.status in ("hit", "miss", "invalidated")]
    if not closed:
        return []
    baseline = _compute_ticker_baseline_means(
        db, sorted({int(r.ticker_id) for r in closed}), [horizon]
    )
    out: list[SignalExcess] = []
    for r in closed:
        base_raw = baseline.get((int(r.ticker_id), horizon))
        if base_raw is None:
            continue
        signed = base_raw if r.direction == "bullish" else -base_raw
        base = signed - float(r.fee_bps) / 100.0
        exit_ret = float(r.exit_return_pct) if r.exit_return_pct is not None else 0.0
        ctx = dict(r.context) if r.context else {}
        out.append(
            SignalExcess(
                signal_date=r.signal_date,
                detector_id=str(r.detector_id),
                strategy=extract_strategy_id(r.detector_id, r.direction, r.sub_type, ctx),
                excess_pct=exit_ret - base,
            )
        )
    return out


def _period(rows: Sequence[MarketRegime]) -> dict[str, Any]:
    dist = _distribution(rows)
    fpy = flips_per_year([r.state for r in rows], [r.date for r in rows])
    return {
        "from": rows[0].date.isoformat() if rows else None,
        "to": rows[-1].date.isoformat() if rows else None,
        "tagged_days": len(rows),
        "distribution": dist,
        "flips_per_year": fpy,
    }


def max_gap_days(db: Session, index_code: str) -> int:
    """Longest calendar gap between consecutive index-level observations (a missing session
    shifts SMA200 and the 20-day slope window)."""
    ds = list(load_closes(db, index_code).index)
    return max(((b - a).days for a, b in zip(ds, ds[1:])), default=0)


def validate(
    db: Session,
    index_code: str,
    version: str = CURRENT_VERSION,
    since: date = date(2015, 1, 1),
    horizon: int = DEFAULT_HORIZON,
) -> dict[str, Any]:
    """The #144 sign-off report over stored regimes (run ``compute`` first).

    Distribution and flip gates apply to the breadth-covered period only: before breadth
    exists, ``bull`` means trend and slope alone, so those days are not comparable. The
    regime-vs-outcome part follows Mirabel's pre-registered rule (``app.regime.report``).
    """
    index = get_index(db, index_code)
    rows = [r for r in stored(db, index.id, version, start=since) if r.state is not None]
    with_b = [r for r in rows if r.breadth is not None]
    without_b = [r for r in rows if r.breadth is None]
    covered = _period(with_b)
    dist = covered["distribution"]
    fpy = covered["flips_per_year"]
    checks = {
        "has_breadth_rows": bool(with_b),
        "every_state_at_least_5pct": bool(with_b)
        and all(v >= MIN_STATE_SHARE for v in dist.values()),
        "no_state_above_60pct": bool(with_b) and all(v <= MAX_STATE_SHARE for v in dist.values()),
        "flips_per_year_below_12": fpy is not None and fpy < MAX_FLIPS_PER_YEAR,
    }
    tagged = episodes([r.date for r in with_b], [r.state for r in with_b])
    return {
        "index_code": index.code,
        "regime_version": version,
        "params": asdict(REGIME_PARAMS[version]),
        "since": since.isoformat(),
        "with_breadth": covered,
        "without_breadth": _period(without_b),
        "series_max_gap_days": max_gap_days(db, index.code),
        "checks": checks,
        "passed": all(checks.values()),
        "horizon_bars": horizon,
        "outcomes": regime_cells(tagged, _signal_excess(db, index, horizon)),
        "caveats": [
            "breadth uses today's index members for all dates (survivorship bias, early "
            "breadth is inflated); it only confirms bull",
            "days without breadth judge bull on trend and slope only and are reported apart",
            "rows before SMA200 exists have no state and are left out",
            "signals exist from 2021 only, so the outcome comparison covers that period",
        ],
    }
