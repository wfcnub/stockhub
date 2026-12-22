"""Market metadata and per-market cost model (#140).

A *market* is the cost/calendar profile of a listing: the exchange it trades on plus its
asset class (US equities and US ETFs share exchanges but are separate markets).

Round-trip costs come from Mirabel's sign-off on #140 and #142 (bps, buy + sell, deducted from
net return the same way as the JCI 40 bps):

- ``IDX``: 40 bps (unchanged).
- ``US_EQ`` / ``US_ETF``: ``id_retail`` 70 bps (default; Indonesian retail app, fee + VAT +
  spread) or ``us_zero_commission`` 25 bps (assumption, not measured).
- Asia (``intl_broker`` default, large-cap lists only; IBKR Singapore 0.08%/side + exchange
  fees/stamp duty + spread/slippage assumption, #142): ``SGX`` 55 bps, ``HKEX`` 55 bps,
  ``TSE`` 30 bps, ``KLSE`` 100 bps.
- Unknown markets keep the 70 bps conservative ``placeholder``.

IDR/USD conversion is a funding cost, not a per-trade one, so it is not in grading.
The profile used is stored on each graded outcome (``fee_profile`` + ``fee_bps``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

ASSET_CLASSES: Final[frozenset[str]] = frozenset(
    {"equity", "etf", "index", "fx", "crypto", "rate", "commodity"}
)

US_EXCHANGES: Final[frozenset[str]] = frozenset(
    {"NYSE", "NASDAQ", "NYSEARCA", "BATS", "AMEX", "US"}
)


@dataclass(frozen=True)
class ExchangeInfo:
    code: str
    name: str
    currency: str
    timezone: str
    yfinance_suffix: str


EXCHANGES: Final[Mapping[str, ExchangeInfo]] = {
    "IDX": ExchangeInfo("IDX", "Indonesia Stock Exchange", "IDR", "Asia/Jakarta", ".JK"),
    "NYSE": ExchangeInfo("NYSE", "New York Stock Exchange", "USD", "America/New_York", ""),
    "NASDAQ": ExchangeInfo("NASDAQ", "Nasdaq", "USD", "America/New_York", ""),
    "NYSEARCA": ExchangeInfo("NYSEARCA", "NYSE Arca", "USD", "America/New_York", ""),
    "BATS": ExchangeInfo("BATS", "Cboe BZX", "USD", "America/New_York", ""),
    "AMEX": ExchangeInfo("AMEX", "NYSE American", "USD", "America/New_York", ""),
    "US": ExchangeInfo("US", "US composite", "USD", "America/New_York", ""),
    "SGX": ExchangeInfo("SGX", "Singapore Exchange", "SGD", "Asia/Singapore", ".SI"),
    "KLSE": ExchangeInfo("KLSE", "Bursa Malaysia", "MYR", "Asia/Kuala_Lumpur", ".KL"),
    "HKEX": ExchangeInfo("HKEX", "Hong Kong Exchanges", "HKD", "Asia/Hong_Kong", ".HK"),
    "TSE": ExchangeInfo("TSE", "Tokyo Stock Exchange", "JPY", "Asia/Tokyo", ".T"),
}

DEFAULT_EXCHANGE: Final[str] = "IDX"


@dataclass(frozen=True)
class FeeProfile:
    name: str
    round_trip_bps: float
    note: str


PLACEHOLDER_PROFILE: Final[FeeProfile] = FeeProfile(
    "placeholder", 70.0, "conservative placeholder until a market profile is signed off"
)

_US_PROFILES: Final[Mapping[str, FeeProfile]] = {
    "id_retail": FeeProfile(
        "id_retail", 70.0, "Indonesian retail app: 0.30%/side + 11% VAT, rounded up for spread"
    ),
    "us_zero_commission": FeeProfile(
        "us_zero_commission", 25.0, "commission-free broker; spread + slippage (assumption)"
    ),
}

MARKET_FEE_PROFILES: Final[Mapping[str, Mapping[str, FeeProfile]]] = {
    "IDX": {"idx": FeeProfile("idx", 40.0, "IDX round trip (existing default)")},
    "US_EQ": _US_PROFILES,
    "US_ETF": _US_PROFILES,
    "SGX": {
        "intl_broker": FeeProfile(
            "intl_broker",
            55.0,
            "IBKR SG 0.08%/side + SGX fees + 25 bps spread/slippage (assumption; large-cap)",
        )
    },
    "KLSE": {
        "intl_broker": FeeProfile(
            "intl_broker",
            100.0,
            "IBKR SG 0.08%/side + KLSE stamp/levies + MYR 43.40/25k flat + 20 bps spread",
        )
    },
    "HKEX": {
        "intl_broker": FeeProfile(
            "intl_broker",
            55.0,
            "IBKR SG 0.08%/side + HKEX stamp/levies + 15 bps spread/slippage (assumption)",
        )
    },
    "TSE": {
        "intl_broker": FeeProfile(
            "intl_broker",
            30.0,
            "IBKR SG 0.08%/side + TSE fees + 10 bps spread/slippage (assumption; large-cap)",
        )
    },
}

DEFAULT_FEE_PROFILE: Final[Mapping[str, str]] = {
    "IDX": "idx",
    "US_EQ": "id_retail",
    "US_ETF": "id_retail",
    "SGX": "intl_broker",
    "KLSE": "intl_broker",
    "HKEX": "intl_broker",
    "TSE": "intl_broker",
}


def market_code(exchange: str | None, asset_class: str | None = "equity") -> str:
    """Cost/calendar market of a listing, e.g. ``IDX``, ``US_EQ``, ``US_ETF``, ``SGX``."""
    ex = (exchange or DEFAULT_EXCHANGE).strip().upper()
    if ex in US_EXCHANGES:
        return "US_ETF" if (asset_class or "").lower() == "etf" else "US_EQ"
    return ex


REWRITE_MARKETS: Final[tuple[str, ...]] = ("IDX", "US", "SGX", "HKEX", "KLSE", "TSE")


def rewrite_market(exchange: str | None) -> str:
    """Market whose dividend-rewrite switch and limit apply (#381). US ETFs count as ``US``."""
    ex = (exchange or "IDX").strip().upper()
    return "US" if ex in US_EXCHANGES else ex


MARKET_LABELS: Final[Mapping[str, str]] = {
    "US_EQ": "US stocks",
    "US_ETF": "US ETFs",
    "IDX": "IDX",
    "SGX": "SGX",
    "HKEX": "HKEX",
    "TSE": "TSE",
    "KLSE": "KLSE",
}


def market_label(market: str | None) -> str | None:
    """Human-readable label for a ``rating_market`` code (e.g. ``US_EQ`` -> ``US stocks``)."""
    if not market:
        return None
    code = market.strip().upper()
    return MARKET_LABELS.get(code, code)


# What a US ETF holds when it is not equities (#142, Mirabel's review of #316). All US ETFs share
# asset_class ``etf``; these are measured against no equity index: no relative strength vs the
# S&P 500 (rs_breakout skips them) and no index benchmark in the lab or the live leaderboard.
# Every other ETF (and every non-ETF listing) counts as ``equity``.
ETF_UNDERLYING: Final[Mapping[str, str]] = {
    "TLT": "rates",
    "IEF": "rates",
    "HYG": "credit",
    "GLD": "commodity",
    "SLV": "commodity",
    "USO": "commodity",
}


def underlying(symbol: str | None, exchange: str | None, asset_class: str | None) -> str:
    """``equity`` unless the listing is a US ETF in ``ETF_UNDERLYING``."""
    if (asset_class or "").lower() != "etf":
        return "equity"
    if (exchange or "").strip().upper() not in US_EXCHANGES:
        return "equity"
    return ETF_UNDERLYING.get((symbol or "").strip().upper(), "equity")


def has_equity_benchmark(symbol: str | None, exchange: str | None, asset_class: str | None) -> bool:
    """Whether an equity index level is a fair benchmark for this listing."""
    return underlying(symbol, exchange, asset_class) == "equity"


def validate_fee_overrides(overrides: Mapping[str, str]) -> dict[str, str]:
    """Check a ``{market: profile}`` override map against the known profiles."""
    out: dict[str, str] = {}
    for market, profile in overrides.items():
        m = market.strip().upper()
        if m not in MARKET_FEE_PROFILES:
            raise ValueError(f"unknown market {market!r} in fee profile overrides")
        if profile not in MARKET_FEE_PROFILES[m]:
            known = sorted(MARKET_FEE_PROFILES[m])
            raise ValueError(f"unknown fee profile {profile!r} for {m}; known: {known}")
        out[m] = profile
    return out


def resolve_fee_profile(
    exchange: str | None,
    asset_class: str | None = "equity",
    overrides: Mapping[str, str] | None = None,
) -> FeeProfile:
    """Round-trip cost profile used to grade a listing (override, else the market default)."""
    market = market_code(exchange, asset_class)
    profiles = MARKET_FEE_PROFILES.get(market)
    if profiles is None:
        return PLACEHOLDER_PROFILE
    if overrides is None:
        from app.config import settings

        overrides = settings.MARKET_FEE_PROFILES
    name = overrides.get(market, DEFAULT_FEE_PROFILE[market])
    return profiles.get(name, profiles[DEFAULT_FEE_PROFILE[market]])


def canonical_id(exchange: str, symbol: str) -> str:
    """``EXCHANGE:SYMBOL``, the stable cross-market ticker id (e.g. ``IDX:BBCA``)."""
    return f"{exchange.strip().upper()}:{symbol.strip().upper()}"


def split_ticker_ref(ref: str) -> tuple[str | None, str]:
    """Split ``"IDX:BBCA"`` into ``("IDX", "BBCA")``; a bare ``"BBCA"`` gives ``(None, "BBCA")``."""
    text = ref.strip().upper()
    exchange, sep, symbol = text.partition(":")
    if not sep:
        return None, text
    return (exchange.strip() or None), symbol.strip()


def exchange_defaults(exchange: str | None) -> ExchangeInfo | None:
    return EXCHANGES.get((exchange or "").strip().upper())
