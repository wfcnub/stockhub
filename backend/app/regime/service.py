"""Compute, store and validate market regimes (#144).

The index level comes from the macro series of the index (``INDEX_SERIES``, synced by
``python -m app.macro sync``). Breadth is the share of the index's active members whose close
is above their own 50-day mean, from ``prices``. Today's membership is used for the whole
history, so early breadth carries a survivorship bias; the validation report says so.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.detectors.base import DEFAULT_HORIZON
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
from app.signals.stats import (
    DEFAULT_BOOTSTRAP_SAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    _aggregate_group,
    _compute_ticker_baseline_means,
    _OutcomeRow,
    extract_strategy_id,
)

# Index code -> macro series code of its level.
INDEX_SERIES: dict[str, str] = {"JCI": "JKSE", "SP500": "SPX", "NDX": "NDX100"}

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


def _excess_by_regime(
    db: Session, index: Index, state_by_date: dict[date, str], horizon: int
) -> list[dict[str, Any]]:
    raw = db.execute(
        select(
            SignalEvent.ticker_id,
            Ticker.symbol,
            SignalEvent.detector_id,
            SignalEvent.detector_version,
            SignalEvent.signal_date,
            SignalEvent.direction,
            SignalEvent.sub_type,
            SignalEvent.context,
            SignalOutcome.status,
            SignalOutcome.exit_return_pct,
            SignalOutcome.fee_bps,
            SignalOutcome.mfe_pct,
            SignalOutcome.mae_pct,
        )
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .where(Ticker.index_id == index.id, SignalOutcome.horizon_bars == horizon)
    ).all()
    groups: dict[tuple[str, str, str], list[_OutcomeRow]] = defaultdict(list)
    for r in raw:
        state = state_by_date.get(r.signal_date)
        if state is None:
            continue
        ctx = dict(r.context) if r.context else {}
        strategy = extract_strategy_id(r.detector_id, r.direction, r.sub_type, ctx)
        groups[(r.detector_id, strategy, state)].append(
            _OutcomeRow(
                ticker_id=int(r.ticker_id),
                symbol=str(r.symbol),
                index_code=index.code,
                detector_id=str(r.detector_id),
                detector_version=str(r.detector_version),
                signal_date=r.signal_date,
                direction=str(r.direction),
                sub_type=str(r.sub_type),
                context=ctx,
                bucket={},
                horizon_bars=horizon,
                status=str(r.status),
                exit_return_pct=None if r.exit_return_pct is None else float(r.exit_return_pct),
                fee_bps=float(r.fee_bps),
                mfe_pct=None if r.mfe_pct is None else float(r.mfe_pct),
                mae_pct=None if r.mae_pct is None else float(r.mae_pct),
            )
        )
    if not groups:
        return []
    tickers = sorted({row.ticker_id for rows in groups.values() for row in rows})
    baseline = _compute_ticker_baseline_means(db, tickers, [horizon])
    rng = np.random.default_rng(DEFAULT_BOOTSTRAP_SEED)
    out = []
    for (detector_id, strategy, state), rows in sorted(groups.items()):
        s = _aggregate_group(rows, baseline, n_bootstrap=DEFAULT_BOOTSTRAP_SAMPLES, rng=rng)
        suppressed = bool(s["low_sample"])
        out.append(
            {
                "detector_id": detector_id,
                "strategy": strategy,
                "regime": state,
                "n": s["n"],
                "suppressed": suppressed,
                "baseline_excess_pct": None if suppressed else s["baseline_excess_pct"],
                "ci_low": None if suppressed else s["baseline_excess_ci_low"],
                "ci_high": None if suppressed else s["baseline_excess_ci_high"],
            }
        )
    return out


def validate(
    db: Session,
    index_code: str,
    version: str = CURRENT_VERSION,
    since: date = date(2015, 1, 1),
    horizon: int = DEFAULT_HORIZON,
) -> dict[str, Any]:
    """The #144 sign-off report over stored regimes (run ``compute`` first)."""
    index = get_index(db, index_code)
    rows = stored(db, index.id, version, start=since)
    tagged = [r for r in rows if r.state is not None]
    dist = _distribution(rows)
    fpy = flips_per_year([r.state for r in tagged], [r.date for r in tagged])
    with_breadth = sum(1 for r in tagged if r.breadth is not None)
    checks = {
        "has_rows": bool(tagged),
        "every_state_at_least_5pct": bool(tagged)
        and all(v >= MIN_STATE_SHARE for v in dist.values()),
        "no_state_above_60pct": bool(tagged) and all(v <= MAX_STATE_SHARE for v in dist.values()),
        "flips_per_year_below_12": fpy is not None and fpy < MAX_FLIPS_PER_YEAR,
    }
    return {
        "index_code": index.code,
        "regime_version": version,
        "params": asdict(REGIME_PARAMS[version]),
        "since": since.isoformat(),
        "first_tagged": tagged[0].date.isoformat() if tagged else None,
        "last_tagged": tagged[-1].date.isoformat() if tagged else None,
        "tagged_days": len(tagged),
        "breadth_coverage": (with_breadth / len(tagged)) if tagged else 0.0,
        "distribution": dist,
        "flips_per_year": fpy,
        "checks": checks,
        "passed": all(checks.values()),
        "horizon_bars": horizon,
        "baseline_excess_by_regime": _excess_by_regime(
            db, index, {r.date: r.state for r in tagged if r.state}, horizon
        ),
        "caveats": [
            "breadth uses today's index members for all dates (survivorship bias)",
            "days without breadth judge bull on trend and slope only",
            "groups with n < 30 are suppressed",
        ],
    }
