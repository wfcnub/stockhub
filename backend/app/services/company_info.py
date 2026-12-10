"""Map Yahoo Finance quote-summary data ("info") to the tickers profile and a key_metrics row.

Pure functions (no DB, no network) so the mapping is unit-tested on its own.

Units follow API_CONTRACT.md (`GET /tickers/{symbol}`): market_cap in the quote currency (IDR for
IDX), pe_ratio and pbv as plain ratios, eps per share, dividend_yield and roe in percent.
Yahoo gives `dividendYield` already in percent (5.92 means 5.92 %) but `returnOnEquity` as a
fraction (0.212 means 21.2 %), so only roe is scaled.

Yahoo's `priceToBook` divides the quote-currency price by a book value per share in the
company's reporting currency, so for an IDX name that reports in USD (e.g. BREN, MDKA) it comes
out about 16,000x too high (#233). pbv is therefore dropped when `financialCurrency` differs
from `currency`, and any pbv above PBV_MAX is treated as bad data.
"""

from __future__ import annotations

import logging
import math
from datetime import date, datetime, timezone
from typing import Any, Optional

NAME_MAX = 255  # tickers.name VARCHAR(255)
SECTOR_MAX = 100  # tickers.sector / tickers.industry VARCHAR(100)
BIGINT_MAX = 2**63 - 1

PBV_MAX = 1000.0  # no listed company trades at 1000x book; larger values are unit errors

logger = logging.getLogger(__name__)

METRIC_FIELDS = ("market_cap", "pe_ratio", "pbv", "dividend_yield", "eps", "roe")


def _text(value: Any, limit: int) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:limit] or None


def _finite(value: Any) -> Optional[float]:
    """A finite float, else None (Yahoo sometimes sends 'Infinity', NaN or strings)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if math.isfinite(number) else None


def _epoch_date(value: Any) -> Optional[date]:
    number = _finite(value)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc).date()
    except OverflowError, OSError, ValueError:
        return None


def parse_profile(info: dict[str, Any]) -> dict[str, str]:
    """Non-empty profile fields only, so a sparse response never blanks stored values."""
    profile = {
        "name": _text(info.get("longName"), NAME_MAX) or _text(info.get("shortName"), NAME_MAX),
        "sector": _text(info.get("sector"), SECTOR_MAX),
        "industry": _text(info.get("industry"), SECTOR_MAX),
    }
    return {key: value for key, value in profile.items() if value is not None}


def _pbv(info: dict[str, Any]) -> Optional[float]:
    """Price to book, or None when the currencies differ or the value is implausible."""
    pbv = _finite(info.get("priceToBook"))
    if pbv is None:
        return None
    quote, reporting = info.get("currency"), info.get("financialCurrency")
    if isinstance(quote, str) and isinstance(reporting, str) and quote.upper() != reporting.upper():
        logger.info(
            "dropping pbv %s for %s: price in %s, book value in %s",
            pbv,
            info.get("symbol"),
            quote,
            reporting,
        )
        return None
    if pbv > PBV_MAX:
        logger.info("dropping implausible pbv %s for %s", pbv, info.get("symbol"))
        return None
    return pbv


def parse_key_metrics(info: dict[str, Any]) -> dict[str, Any]:
    """Metric columns for one key_metrics row; {} when Yahoo has no metric at all."""
    market_cap = _finite(info.get("marketCap"))
    roe = _finite(info.get("returnOnEquity"))
    if market_cap is not None and not 0 <= market_cap <= BIGINT_MAX:
        market_cap = None
    metrics: dict[str, Any] = {
        "market_cap": int(market_cap) if market_cap is not None else None,
        "pe_ratio": _finite(info.get("trailingPE")),
        "pbv": _pbv(info),
        "dividend_yield": _finite(info.get("dividendYield")),
        "eps": _finite(info.get("trailingEps")),
        "roe": roe * 100 if roe is not None else None,
    }
    if all(metrics[field] is None for field in METRIC_FIELDS):
        return {}

    # Fiscal period of the latest reported quarter, only for calendar fiscal years (the IDX
    # norm); other year ends would need the company's own quarter numbering.
    quarter_end = _epoch_date(info.get("mostRecentQuarter"))
    year_end = _epoch_date(info.get("lastFiscalYearEnd"))
    if quarter_end and year_end and (year_end.month, year_end.day) == (12, 31):
        metrics["fiscal_year"] = quarter_end.year
        metrics["fiscal_quarter"] = (quarter_end.month - 1) // 3 + 1
    else:
        metrics["fiscal_year"] = None
        metrics["fiscal_quarter"] = None
    return metrics
