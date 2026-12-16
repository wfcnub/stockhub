"""Versioned price corrections applied before upserting fetched bars (#350).

Protects repaired historical bars (e.g. #249 TMAS, FISH, PPGL) from being
overwritten by a ``--full`` or historical Yahoo Finance sync while upstream
still serves broken data, and detects when upstream fixes the defect so the
entry can be retired via data-health.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

import numpy as np
import pandas as pd
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

CorrectionKind = Literal["drop_bar", "rescale_before"]
CorrectionStatus = Literal["applied", "obsolete", "uncovered"]

# Tolerance around expected split ratio when checking whether an unadjusted step is still present.
_RATIO_TOLERANCE = 0.20
# Price columns rescaled by dividing by ratio; Volume is multiplied by ratio.
_PRICE_COLUMNS = ("Open", "High", "Low", "Close", "Adj Close")


@dataclass(frozen=True)
class PriceCorrection:
    id: str
    exchange: str
    symbol: str
    kind: CorrectionKind
    target_date: date
    ratio: float | None
    reason: str
    issue_url: str


@dataclass(frozen=True)
class CorrectionOutcome:
    correction_id: str
    status: CorrectionStatus
    detail: str


PRICE_CORRECTIONS: tuple[PriceCorrection, ...] = (
    PriceCorrection(
        id="idx-tmas-2023-05-23-drop",
        exchange="IDX",
        symbol="TMAS",
        kind="drop_bar",
        target_date=date(2023, 5, 23),
        ratio=None,
        reason="Corrupt zero-volume placeholder bar (38.5833 between ~255-266 bars)",
        issue_url="https://github.com/wfcnub/stockhub/issues/249",
    ),
    PriceCorrection(
        id="idx-fish-2025-09-01-rescale",
        exchange="IDX",
        symbol="FISH",
        kind="rescale_before",
        target_date=date(2025, 9, 1),
        ratio=10.0,
        reason="Unadjusted 10:1 split (step on 2025-09-01 before 2025-09-09 ex-date)",
        issue_url="https://github.com/wfcnub/stockhub/issues/249",
    ),
    PriceCorrection(
        id="idx-ppgl-2026-10-26-rescale",
        exchange="IDX",
        symbol="PPGL",
        kind="rescale_before",
        target_date=date(2026, 10, 26),
        ratio=5.0 / 3.0,
        reason="Unadjusted 5:3 split (step on 2026-10-26 before 2026-11-03 ex-date)",
        issue_url="https://github.com/wfcnub/stockhub/issues/249",
    ),
)

CORRECTIONS_BY_ID: dict[str, PriceCorrection] = {c.id: c for c in PRICE_CORRECTIONS}


def _bar_dates(df: pd.DataFrame) -> list[date]:
    source = df["Date"] if "Date" in df.columns else df.index
    dates: list[date] = []
    for idx in source:
        if isinstance(idx, datetime):
            dates.append(idx.date())
        elif isinstance(idx, date):
            dates.append(idx)
        else:
            dates.append(pd.Timestamp(idx).date())
    return dates


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        val = float(value)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None
    return val if np.isfinite(val) else None


def _looks_like_placeholder(
    df: pd.DataFrame, pos: int, dates: list[date]
) -> tuple[bool | None, str]:
    """Return (is_placeholder, detail). None means no neighbour bars to verify against."""
    row = df.iloc[pos]
    vol = _safe_float(row["Volume"]) if "Volume" in df.columns else None
    close = _safe_float(row["Close"]) if "Close" in df.columns else None
    is_zero_vol = vol is None or vol == 0.0

    # Find nearest preceding and following positive closes in the fetched window.
    neighbours: list[float] = []
    for i in range(pos - 1, -1, -1):
        c = _safe_float(df.iloc[i]["Close"]) if "Close" in df.columns else None
        if c is not None and c > 0:
            neighbours.append(c)
            break
    for i in range(pos + 1, len(dates)):
        c = _safe_float(df.iloc[i]["Close"]) if "Close" in df.columns else None
        if c is not None and c > 0:
            neighbours.append(c)
            break

    if not neighbours:
        if is_zero_vol:
            return None, f"bar on {dates[pos]} has zero volume and no neighbours in fetch window"
        return False, f"bar on {dates[pos]} has volume={vol:g} (not placeholder)"

    ref_close = sum(neighbours) / len(neighbours)
    if close is None or close <= 0:
        return True, f"bar on {dates[pos]} has non-positive close={close}"

    ratio = close / ref_close
    off_scale = ratio < 0.5 or ratio > 2.0
    if is_zero_vol and off_scale:
        return (
            True,
            f"placeholder bar on {dates[pos]} (close={close:.4g} vs ref={ref_close:.4g}, vol=0)",
        )
    return (
        False,
        f"bar on {dates[pos]} looks normal (close={close:.4g} vs ref={ref_close:.4g}, vol={vol})",
    )


def _step_is_present(
    pre_close: float | None, post_close: float | None, expected_ratio: float
) -> tuple[bool, float | None]:
    if pre_close is None or post_close is None or pre_close <= 0 or post_close <= 0:
        return False, None
    observed = pre_close / post_close
    rel_err = abs(observed / expected_ratio - 1.0)
    closer_to_ratio = abs(observed - expected_ratio) < abs(observed - 1.0)
    return (rel_err <= _RATIO_TOLERANCE and closer_to_ratio), observed


def apply_price_corrections(
    df: pd.DataFrame,
    *,
    exchange: str,
    symbol: str,
    corrections: Sequence[PriceCorrection] = PRICE_CORRECTIONS,
) -> tuple[pd.DataFrame, list[CorrectionOutcome]]:
    """Apply matching versioned corrections to fetched bars before DB upsert.

    Silent no-op when the fetched window holds no bars before a rescale cutoff
    or does not include a drop target date.
    """
    if df.empty:
        return df, []

    ex = exchange.upper()
    sym = symbol.upper()
    matching = [c for c in corrections if c.exchange.upper() == ex and c.symbol.upper() == sym]
    if not matching:
        return df, []

    out = df.copy()
    outcomes: list[CorrectionOutcome] = []

    for corr in matching:
        if out.empty:
            break
        dates = _bar_dates(out)

        if corr.kind == "drop_bar":
            positions = [i for i, d in enumerate(dates) if d == corr.target_date]
            if not positions:
                continue  # Normal incremental fetch: silent no-op.
            pos = positions[0]
            is_ph, detail = _looks_like_placeholder(out, pos, dates)
            if is_ph is True:
                out = out.drop(index=out.index[pos])
                logger.info(
                    "Price correction %s applied: dropped %s (%s)",
                    corr.id,
                    corr.target_date,
                    detail,
                )
                outcomes.append(CorrectionOutcome(corr.id, "applied", detail))
            elif is_ph is None:
                out = out.drop(index=out.index[pos])
                logger.warning(
                    "Price correction %s uncovered: left %s unwritten (%s)",
                    corr.id,
                    corr.target_date,
                    detail,
                )
                outcomes.append(CorrectionOutcome(corr.id, "uncovered", detail))
            else:
                logger.warning(
                    "Price correction %s no longer applies (upstream fixed): kept %s (%s)",
                    corr.id,
                    corr.target_date,
                    detail,
                )
                outcomes.append(CorrectionOutcome(corr.id, "obsolete", detail))

        elif corr.kind == "rescale_before":
            assert corr.ratio is not None and corr.ratio > 0
            pre_mask = [d < corr.target_date for d in dates]
            if not any(pre_mask):
                continue  # Normal incremental fetch: silent no-op.

            post_mask = [d >= corr.target_date for d in dates]
            if not any(post_mask):
                dropped = sum(pre_mask)
                out = out.loc[[not m for m in pre_mask]]
                detail = (
                    f"fetch window does not span {corr.target_date}; "
                    f"left {dropped} pre-cutoff bar(s) unwritten"
                )
                logger.warning("Price correction %s uncovered: %s", corr.id, detail)
                outcomes.append(CorrectionOutcome(corr.id, "uncovered", detail))
                continue

            last_pre_idx = max(i for i, m in enumerate(pre_mask) if m)
            first_post_idx = min(i for i, m in enumerate(post_mask) if m)
            pre_close = (
                _safe_float(out.iloc[last_pre_idx]["Close"]) if "Close" in out.columns else None
            )
            post_close = (
                _safe_float(out.iloc[first_post_idx]["Close"]) if "Close" in out.columns else None
            )
            present, observed = _step_is_present(pre_close, post_close, corr.ratio)

            if present:
                mask_arr = np.array(pre_mask, dtype=bool)
                for col in _PRICE_COLUMNS:
                    if col in out.columns:
                        out.loc[mask_arr, col] = out.loc[mask_arr, col].astype(float) / corr.ratio
                if "Volume" in out.columns:
                    vol_series = out.loc[mask_arr, "Volume"].astype(float) * corr.ratio
                    out.loc[mask_arr, "Volume"] = np.rint(vol_series)
                detail = (
                    f"rescaled {int(mask_arr.sum())} bar(s) before {corr.target_date} "
                    f"by {corr.ratio:.6g} (observed step {observed:.4g})"
                )
                logger.info("Price correction %s applied: %s", corr.id, detail)
                outcomes.append(CorrectionOutcome(corr.id, "applied", detail))
            elif observed is None or abs(observed - corr.ratio) < abs(observed - 1.0):
                # Neither the known defect nor a clean series (missing close at the cutoff, or a
                # step of another size): calling it fixed would store the bad prices (#350).
                obs_str = f"{observed:.4g}" if observed is not None else "n/a"
                dropped = sum(pre_mask)
                out = out.loc[[not m for m in pre_mask]]
                detail = (
                    f"unclear step at {corr.target_date} (observed ratio={obs_str}, "
                    f"expected={corr.ratio:.6g}); left {dropped} pre-cutoff bar(s) unwritten"
                )
                logger.warning("Price correction %s uncovered: %s", corr.id, detail)
                outcomes.append(CorrectionOutcome(corr.id, "uncovered", detail))
            else:
                obs_str = f"{observed:.4g}"
                detail = (
                    f"step absent at {corr.target_date} (observed ratio={obs_str}, "
                    f"expected={corr.ratio:.6g}); skipped rescale"
                )
                logger.warning(
                    "Price correction %s no longer applies (upstream fixed): %s",
                    corr.id,
                    detail,
                )
                outcomes.append(CorrectionOutcome(corr.id, "obsolete", detail))

    return out, outcomes


def record_correction_outcomes(
    db: Session,
    outcomes: Sequence[CorrectionOutcome],
    now: datetime,
) -> None:
    """Persist the latest evaluation status for each checked correction."""
    if not outcomes:
        return
    from app.models.price_correction import PriceCorrectionStatus

    for outcome in outcomes:
        stmt = (
            pg_insert(PriceCorrectionStatus)
            .values(
                correction_id=outcome.correction_id,
                status=outcome.status,
                checked_at=now,
                detail=outcome.detail[:300],
            )
            .on_conflict_do_update(
                index_elements=[PriceCorrectionStatus.correction_id],
                set_={
                    "status": outcome.status,
                    "checked_at": now,
                    "detail": outcome.detail[:300],
                },
            )
        )
        db.execute(stmt)
