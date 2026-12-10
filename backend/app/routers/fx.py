"""Daily FX rates from the stored macro series (#143, for the currency toggle of #148).

Every FX series is stored as units of a currency per 1 USD, so ``rates[Q]`` for base ``B`` is
``per_usd[Q] / per_usd[B]``: how many Q one B buys. Each leg is the newest observation on or
before ``date`` (or the newest stored one).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.macro.series import FX_CURRENCIES, FX_SERIES
from app.models.macro import MacroObservation, MacroSeries
from app.schemas.common import NO_NUL_PATTERN, errors
from app.schemas.macro import FxRatesResponse

router = APIRouter(prefix="/fx", tags=["fx"])


def _codes(raw: str, name: str) -> list[str]:
    out: list[str] = []
    for part in raw.split(","):
        code = part.strip().upper()
        if not code:
            continue
        if code not in FX_CURRENCIES:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unknown {name} currency {part.strip()!r}; "
                    f"supported: {', '.join(FX_CURRENCIES)}"
                ),
            )
        if code not in out:
            out.append(code)
    return out


def _leg(db: Session, currency: str, on: Optional[date]) -> Optional[tuple[float, date]]:
    """(units per 1 USD, observation date) for one currency, or None without data."""
    if currency == "USD":
        return None
    query = (
        select(MacroObservation.value, MacroObservation.date)
        .join(MacroSeries)
        .where(MacroSeries.code == FX_SERIES[currency])
    )
    if on is not None:
        query = query.where(MacroObservation.date <= on)
    row = db.execute(query.order_by(MacroObservation.date.desc()).limit(1)).first()
    return (float(row[0]), row[1]) if row else None


@router.get("/rates", response_model=FxRatesResponse, responses=errors(400, 404))
def get_fx_rates(
    base: Annotated[
        str,
        Query(max_length=3, pattern=NO_NUL_PATTERN, description="Base currency, e.g. IDR"),
    ] = "USD",
    quotes: Annotated[
        Optional[str],
        Query(
            max_length=100,
            pattern=NO_NUL_PATTERN,
            description="Comma-separated quote currencies (default: every supported one)",
        ),
    ] = None,
    quote: Annotated[
        Optional[str],
        Query(
            max_length=100,
            pattern=NO_NUL_PATTERN,
            description="Alias of quotes (merged with it when both are given)",
        ),
    ] = None,
    on: Annotated[
        Optional[date],
        Query(alias="date", description="Rates as of this date (YYYY-MM-DD); default latest"),
    ] = None,
    db: Session = Depends(get_db),
):
    """Cross rates between USD, IDR, SGD, HKD, MYR and JPY from the daily Yahoo FX closes."""
    base_codes = _codes(base, "base")
    if len(base_codes) != 1:
        raise HTTPException(status_code=400, detail="base must be one currency code")
    b = base_codes[0]
    raw_quotes = ",".join(q for q in (quotes, quote) if q)
    wanted = _codes(raw_quotes, "quote") if raw_quotes else [c for c in FX_CURRENCIES if c != b]
    if not wanted:
        raise HTTPException(status_code=400, detail="quotes is empty")

    legs: dict[str, Optional[tuple[float, date]]] = {}
    missing: list[str] = []
    for code in {b, *wanted}:
        legs[code] = _leg(db, code, on)
        if code != "USD" and legs[code] is None:
            missing.append(code)
    if missing:
        when = f" on or before {on.isoformat()}" if on else ""
        raise HTTPException(
            status_code=404,
            detail=(
                f"No stored USD rate for {', '.join(sorted(missing))}{when}; "
                "run python -m app.macro sync"
            ),
        )

    def per_usd(code: str) -> tuple[float, Optional[date]]:
        leg = legs[code]
        return (1.0, None) if leg is None else leg

    b_value, b_date = per_usd(b)
    rates: dict[str, float] = {}
    dates: dict[str, str] = {}
    newest: list[date] = []
    for q in wanted:
        q_value, q_date = per_usd(q)
        rates[q] = q_value / b_value
        leg_dates = [d for d in (b_date, q_date) if d is not None]
        if leg_dates:
            dates[q] = min(leg_dates).isoformat()
            newest.extend(leg_dates)
    return {
        "base": b,
        "date": on.isoformat() if on else (max(newest).isoformat() if newest else None),
        "as_of": min(dates.values()) if dates else None,
        "source": "yahoo",
        "rates": rates,
        "dates": dates,
    }
