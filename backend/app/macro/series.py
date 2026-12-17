"""The macro and cross-asset series StockHub tracks (#143).

Yahoo is used where its daily bar is reliable; FRED where it is the reference source. Each
series has a clock (``tz``) and a ``final_after`` local time: a Yahoo bar dated today is stored
only after that time, the same rule as prices (#141). ``final_after=None`` means the bar is
final when the local day ends (crypto, FX). FRED only publishes final values, so FRED series
need no cutoff.

Known gaps (no reliable free daily source checked on 2026-12-10):

- Newcastle coal (Yahoo ``MTF=F``: no data), Malaysian CPO (``FCPO=F``: not found), LME nickel
  (``NI=F``: not found). FRED carries the IMF *monthly* averages, stored as the ``*_M`` series.
- Indonesia 10-year government bond yield: no free daily or monthly series found (FRED's OECD
  ``IRLTLT01IDM156N`` does not exist). Left out until a source is agreed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from typing import Literal, Optional

Source = Literal["yahoo", "fred"]
Frequency = Literal["daily", "monthly"]


@dataclass(frozen=True)
class MacroSeriesDef:
    code: str
    name: str
    source: Source
    source_symbol: str
    unit: str
    tz: str = "America/New_York"
    final_after: Optional[time] = None
    frequency: Frequency = "daily"
    trades_weekends: bool = False


# US futures and index bars close at 17:00 New York (CME/ICE settlement window); 17:15 leaves
# a margin. These cutoffs are assumptions like the #141 market cutoffs.
_NY_FUTURES = time(17, 15)

SERIES: tuple[MacroSeriesDef, ...] = (
    MacroSeriesDef("USDIDR", "USD/IDR exchange rate", "yahoo", "IDR=X", "IDR", tz="Europe/London"),
    MacroSeriesDef("USDSGD", "USD/SGD exchange rate", "yahoo", "SGD=X", "SGD", tz="Europe/London"),
    MacroSeriesDef("USDHKD", "USD/HKD exchange rate", "yahoo", "HKD=X", "HKD", tz="Europe/London"),
    MacroSeriesDef("USDMYR", "USD/MYR exchange rate", "yahoo", "MYR=X", "MYR", tz="Europe/London"),
    MacroSeriesDef("USDJPY", "USD/JPY exchange rate", "yahoo", "JPY=X", "JPY", tz="Europe/London"),
    MacroSeriesDef("DXY", "US Dollar Index", "yahoo", "DX-Y.NYB", "index", final_after=_NY_FUTURES),
    MacroSeriesDef(
        "GOLD",
        "Gold futures (COMEX front month)",
        "yahoo",
        "GC=F",
        "USD/oz",
        final_after=_NY_FUTURES,
    ),
    MacroSeriesDef(
        "BRENT",
        "Brent crude futures (front month)",
        "yahoo",
        "BZ=F",
        "USD/bbl",
        final_after=_NY_FUTURES,
    ),
    MacroSeriesDef("BTC", "Bitcoin", "yahoo", "BTC-USD", "USD", tz="UTC", trades_weekends=True),
    MacroSeriesDef("ETH", "Ether", "yahoo", "ETH-USD", "USD", tz="UTC", trades_weekends=True),
    MacroSeriesDef(
        "VIX", "CBOE Volatility Index", "yahoo", "^VIX", "index", final_after=_NY_FUTURES
    ),
    # Index levels for the market regime classifier (#144): IDX closes at 16:00 WIB (17:00
    # leaves a margin, like SYNC_BAR_FINAL_AFTER); US cash indexes close at 16:00 New York.
    MacroSeriesDef(
        "JKSE",
        "Jakarta Composite Index level",
        "yahoo",
        "^JKSE",
        "index",
        tz="Asia/Jakarta",
        final_after=time(17, 0),
    ),
    MacroSeriesDef(
        "SPX", "S&P 500 index level", "yahoo", "^GSPC", "index", final_after=_NY_FUTURES
    ),
    MacroSeriesDef(
        "NDX100", "Nasdaq-100 index level", "yahoo", "^NDX", "index", final_after=_NY_FUTURES
    ),
    # Asia Wave 2 large-cap index levels (#142); cutoffs match DEFAULT_BAR_FINAL_AFTER.
    MacroSeriesDef(
        "STI",
        "Straits Times Index level",
        "yahoo",
        "^STI",
        "index",
        tz="Asia/Singapore",
        final_after=time(17, 30),
    ),
    MacroSeriesDef(
        "HSI",
        "Hang Seng Index level",
        "yahoo",
        "^HSI",
        "index",
        tz="Asia/Hong_Kong",
        final_after=time(16, 40),
    ),
    MacroSeriesDef(
        "N225",
        "Nikkei 225 index level",
        "yahoo",
        "^N225",
        "index",
        tz="Asia/Tokyo",
        final_after=time(16, 0),
    ),
    MacroSeriesDef(
        "KLCI",
        "FTSE Bursa Malaysia KLCI level",
        "yahoo",
        "^KLSE",
        "index",
        tz="Asia/Kuala_Lumpur",
        final_after=time(17, 30),
    ),
    MacroSeriesDef("US10Y", "US 10-year Treasury yield (constant maturity)", "fred", "DGS10", "%"),
    MacroSeriesDef(
        "COAL_M",
        "Coal, Australian (IMF monthly average)",
        "fred",
        "PCOALAUUSDM",
        "USD/t",
        frequency="monthly",
    ),
    MacroSeriesDef(
        "CPO_M", "Palm oil (IMF monthly average)", "fred", "PPOILUSDM", "USD/t", frequency="monthly"
    ),
    MacroSeriesDef(
        "NICKEL_M",
        "Nickel (IMF monthly average)",
        "fred",
        "PNICKUSDM",
        "USD/t",
        frequency="monthly",
    ),
)

SERIES_BY_CODE: dict[str, MacroSeriesDef] = {s.code: s for s in SERIES}

# FX series are all quoted as units of the currency per 1 USD (Yahoo ``XXX=X``), so any cross
# rate is a ratio of two of them. Currency -> series code.
FX_SERIES: dict[str, str] = {
    s.code[3:]: s.code
    for s in SERIES
    if s.code.startswith("USD") and s.source_symbol.endswith("=X")
}
FX_CURRENCIES: tuple[str, ...] = ("USD", *FX_SERIES)

# Index code -> macro series code of its level (#144 regime, #150 relative strength).
INDEX_LEVEL_SERIES: dict[str, str] = {
    "JCI": "JKSE",
    "SP500": "SPX",
    "NDX": "NDX100",
    "STI": "STI",
    "HSI": "HSI",
    "N225": "N225",
    "KLCI": "KLCI",
}

# Exchange -> its broad index, for tickers whose home index has no level series (an LQ45
# stock falls back to JCI). Mirrors the frontend's ``regimeIndexFor`` (#278). ``US`` is the
# composite exchange that the SP500, NDX and US_ETF indexes are created with (#142), so a US_ETF
# member (no level series of its own) gets the S&P 500 as its benchmark.
EXCHANGE_BROAD_INDEX: dict[str, str] = {
    "IDX": "JCI",
    "US": "SP500",
    "NASDAQ": "SP500",
    "NYSE": "SP500",
    "NYSEARCA": "SP500",
    "BATS": "SP500",
    "AMEX": "SP500",
    "SGX": "STI",
    "HKEX": "HSI",
    "TSE": "N225",
    "KLSE": "KLCI",
}


def index_level_series_for(index_code: str | None, exchange: str | None = None) -> str | None:
    """Level series of the home index, else of the exchange's broad index; None if neither."""
    series = INDEX_LEVEL_SERIES.get((index_code or "").strip().upper())
    if series is not None:
        return series
    broad = EXCHANGE_BROAD_INDEX.get((exchange or "").strip().upper())
    return INDEX_LEVEL_SERIES.get(broad) if broad else None


def get_series(code: str) -> MacroSeriesDef:
    try:
        return SERIES_BY_CODE[code.strip().upper()]
    except KeyError:
        raise KeyError(
            f"unknown macro series {code!r}; known: {', '.join(SERIES_BY_CODE)}"
        ) from None
