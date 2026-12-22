import ipaddress
import json
from datetime import date, time
from typing import Annotated, Any, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Default same-day cutoffs per market (#141): official close + margin, local wall-clock time.
# Assumptions to recheck against each exchange's published hours before that market goes live:
# NYSE/Nasdaq close 16:00 ET; SGX 17:00 (+closing routine); Bursa 17:00; HKEX 16:00 (+closing
# auction to ~16:10); TSE 15:30 (since Nov 2024).
DEFAULT_MARKET_BAR_FINAL_AFTER: dict[str, str] = {
    "US_EQ": "16:30",
    "US_ETF": "16:30",
    "SGX": "17:30",
    "KLSE": "17:30",
    "HKEX": "16:40",
    "TSE": "16:00",
}


def _parse_list(value: Any) -> Any:
    """Accept a JSON list or a comma-separated string for list settings from env/.env."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            return json.loads(text)
        return [part.strip() for part in text.split(",") if part.strip()]
    return value


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _normalize_database_url(url: str) -> str:
    """Make the PostgreSQL driver explicit (psycopg 3). PostgreSQL is the only supported DB."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    if url.startswith("postgresql+psycopg://"):
        return url
    raise ValueError(
        "DATABASE_URL must be a PostgreSQL URL (postgresql://... or postgresql+psycopg://...)"
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database: required, PostgreSQL only (no default, so a missing setting fails loudly)
    DATABASE_URL: str

    # CORS settings for frontend
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]

    # Active exchanges (written to .env by start.sh; not used by the backend yet)
    ACTIVE_EXCHANGES: Annotated[list[str], NoDecode] = ["IDX"]

    # Data sync settings
    DEFAULT_START_DATE: str = "2021-01-01"
    # Parallel ticker downloads per sync job (threads in the sync worker process).
    SYNC_WORKERS: int = 4
    # Re-fetch this many calendar days before the last stored bar, so late revisions by the
    # data source are picked up by the upsert.
    SYNC_REFETCH_DAYS: int = 7
    # Dividend rewrite (#372): scale the older bars by a new dividend's factor during the sync.
    # Off until the one-time repair is approved and done. A market is rewritten only when this
    # switch is on, the market is listed in DIVIDEND_REWRITE_MARKETS and it has a limit (#381).
    DIVIDEND_REWRITE_ENABLED: bool = False
    # Comma-separated markets, e.g. "IDX,US" (see app.markets.REWRITE_MARKETS; US includes ETFs).
    DIVIDEND_REWRITE_MARKETS: Annotated[list[str], NoDecode] = []
    # Max spread of fetched/stored ratios that count as one scale, and max gap between that
    # ratio and 1 - dividend / last raw close (basis points).
    DIVIDEND_OVERLAP_TOLERANCE_BPS: float = Field(default=1.0, gt=0)
    DIVIDEND_FACTOR_TOLERANCE_BPS: float = Field(default=1.0, gt=0)
    # Above this many tickers of one market needing a rewrite in one run, none of that market is
    # rewritten. A market without a limit stays off: listing it is refused at startup.
    DIVIDEND_REWRITE_MAX_TICKERS_IDX: int = Field(default=50, ge=0)
    DIVIDEND_REWRITE_MAX_TICKERS_US: int = Field(default=50, ge=0)
    DIVIDEND_REWRITE_MAX_TICKERS_SGX: int | None = Field(default=None, ge=0)
    DIVIDEND_REWRITE_MAX_TICKERS_HKEX: int | None = Field(default=None, ge=0)
    DIVIDEND_REWRITE_MAX_TICKERS_KLSE: int | None = Field(default=None, ge=0)
    DIVIDEND_REWRITE_MAX_TICKERS_TSE: int | None = Field(default=None, ge=0)
    # Worker processes of `python -m app.rescale repair` (CT 202: about 400 MiB each).
    DIVIDEND_REPAIR_WORKERS: int = Field(default=2, ge=1)
    # After this many days `python -m app.health check` clears the undo data of a dividend rewrite
    # (#380). The log row stays, so the dividend is never applied twice.
    DIVIDEND_SNAPSHOT_RETENTION_DAYS: int = Field(default=90, ge=1)
    # Full signal-history scans of newly added tickers in one daily update (#374). Tickers above
    # the limit are not scanned at all until a later run.
    SIGNAL_BACKFILL_MAX_TICKERS: int = Field(default=50, ge=1)
    # Macro and cross-asset series (#143): first-sync start and revision window.
    MACRO_DEFAULT_START_DATE: str = "2015-01-01"
    MACRO_REFETCH_DAYS: int = Field(default=10, ge=0)
    # Today's daily bar is only stored after this local time in Asia/Jakarta (WIB, UTC+7).
    # The IDX closing auction and post-trading end before this; the margin covers feed delay.
    SYNC_BAR_FINAL_AFTER: str = "17:00"
    # Same cutoff for other markets (#141), JSON {"MARKET": "HH:MM"} in the listing's local
    # time (DST-aware). Defaults are the official close plus a margin for the closing auction
    # and feed delay. A market not listed here, and crypto/fx, use the 24-hour rule: today's
    # bar is stored only after the local day ended. An "IDX" entry overrides
    # SYNC_BAR_FINAL_AFTER. Given entries are merged over the defaults.
    MARKET_BAR_FINAL_AFTER: Annotated[dict[str, str], NoDecode] = dict(
        DEFAULT_MARKET_BAR_FINAL_AFTER
    )
    # Data-health monitor (#193). Checks look back this many calendar days.
    DATA_HEALTH_LOOKBACK_DAYS: int = Field(30, ge=7, le=365)
    # A stored close the source later changed by more than this percent is a history rewrite.
    DATA_HEALTH_REWRITE_PCT: float = Field(1.0, ge=0)
    # price_revisions rows older than this are pruned by `python -m app.health check`.
    DATA_HEALTH_RETENTION_DAYS: int = Field(180, ge=1)
    # sync_missed: a trading day counts as missed this long after its bar cutoff.
    DATA_HEALTH_SYNC_GRACE_MINUTES: int = Field(60, ge=0)
    # Exchange holidays known in advance, JSON {"MARKET": ["YYYY-MM-DD", ...]} (market codes as
    # in MARKET_BAR_FINAL_AFTER, e.g. "IDX", "US_EQ"). Only sync_missed needs them: the other
    # checks derive the trading calendar from the bars themselves.
    MARKET_HOLIDAYS: Annotated[dict[str, list[date]], NoDecode] = {}
    # Folder with the status files of the scheduled server jobs (#360), only read. Empty: the
    # `jobs` data-health check is left out.
    JOB_STATUS_DIR: str = ""
    # A job still `pending` this long after creation, with no worker holding its lock,
    # is treated as abandoned.
    SYNC_PENDING_GRACE_SECONDS: int = 300
    # Refresh tickers.name/sector/industry and today's key_metrics row from the data source
    # after a ticker's prices (one extra request per synced ticker; failures never fail a ticker).
    SYNC_COMPANY_INFO: bool = True
    # Skip the company-info refresh while the ticker's newest key_metrics row is younger than
    # this many days (#142: 7 = weekly, for large US indexes). 0 = refresh on every sync that
    # wrote prices (the behaviour before #142).
    SYNC_COMPANY_INFO_MAX_AGE_DAYS: int = Field(default=0, ge=0)

    # Yahoo request pacing (#142, see app/tools/rate_limit.py). Names match deploy/.env.example.
    # Minimum seconds between request starts across all sync threads (+ up to 50% jitter);
    # 0 = no pacing.
    YFINANCE_RATE_LIMIT_DELAY: float = Field(default=0.0, ge=0.0)
    # Retries of a "Too Many Requests" answer, with exponential backoff from
    # YFINANCE_BACKOFF_SECONDS (5, 10, 20 s ...). Other errors are not retried here.
    YFINANCE_MAX_RETRIES: int = Field(default=3, ge=0)
    YFINANCE_BACKOFF_SECONDS: float = Field(default=5.0, ge=0.0)
    # Tickers per batched price download (one yf.download call for many symbols). 1 = one
    # request per ticker (the behaviour before #142). A symbol missing from a batch result is
    # fetched on its own.
    YFINANCE_BATCH_SIZE: int = Field(default=1, ge=1, le=200)

    # Per-market grading cost profile overrides (#140), JSON {"MARKET": "profile"}, e.g.
    # {"US_EQ": "us_zero_commission"}. Empty = each market's signed-off default
    # (see app/markets.py). Validated at startup.
    MARKET_FEE_PROFILES: Annotated[dict[str, str], NoDecode] = {}

    # Signal alert API and webhooks (#155)
    # The token bucket is per process: it assumes a single uvicorn worker (docs/ALERTS_API.md).
    ALERT_RATE_LIMIT_PER_MINUTE: int = 60
    ALERT_DELIVERY_TIMEOUT_SECONDS: float = 5.0
    # Total wall-clock budget of one post-sync delivery pass (the heavy-job lock is held meanwhile).
    ALERT_DELIVERY_BUDGET_SECONDS: float = 60.0
    ALERT_DELIVERY_MAX_ATTEMPTS: int = 5
    ALERT_MAX_RESPONSE_BYTES: int = 65536
    # Opt-in LAN receivers (#218): exact hostnames or IP addresses (no CIDR, no wildcards), comma
    # separated. Empty by default. A listed target may resolve to a private address; loopback,
    # link-local, metadata, unspecified and multicast addresses stay blocked even when listed.
    ALERT_WEBHOOK_ALLOWED_TARGETS: Annotated[list[str], NoDecode] = []

    # Signal confluence score weights (#151, signed off by Mirabel). Normalised by their sum;
    # kept in config so the #187 walk-forward can test alternatives.
    CONFLUENCE_WEIGHT_EDGE: float = Field(0.40, ge=0)
    CONFLUENCE_WEIGHT_AGREEMENT: float = Field(0.20, ge=0)
    CONFLUENCE_WEIGHT_FRESHNESS: float = Field(0.20, ge=0)
    CONFLUENCE_WEIGHT_LIQUIDITY: float = Field(0.10, ge=0)
    CONFLUENCE_WEIGHT_FUNDAMENTALS: float = Field(0.10, ge=0)

    # Moving average windows (as specified)
    MA_WINDOWS: Annotated[list[int], NoDecode] = [5, 10, 15, 20, 50, 100, 200]

    # RSI period
    RSI_PERIOD: int = 14

    # MACD settings (standard)
    MACD_FAST: int = 12
    MACD_SLOW: int = 26
    MACD_SIGNAL: int = 9

    @model_validator(mode="after")
    def _check_rewrite_markets(self) -> Self:
        from app.markets import REWRITE_MARKETS

        markets = list(dict.fromkeys(m.strip().upper() for m in self.DIVIDEND_REWRITE_MARKETS))
        for market in markets:
            if market not in REWRITE_MARKETS:
                raise ValueError(
                    f"unknown market {market!r} in DIVIDEND_REWRITE_MARKETS; "
                    f"known: {', '.join(REWRITE_MARKETS)}"
                )
            if getattr(self, f"DIVIDEND_REWRITE_MAX_TICKERS_{market}") is None:
                raise ValueError(
                    f"DIVIDEND_REWRITE_MARKETS lists {market}: "
                    f"set DIVIDEND_REWRITE_MAX_TICKERS_{market} first"
                )
        self.DIVIDEND_REWRITE_MARKETS = markets
        return self

    def dividend_rewrite_limit(self, market: str) -> int | None:
        """Tickers of ``market`` one run may rewrite; None when the market is not rewritten."""
        if not self.DIVIDEND_REWRITE_ENABLED or market not in self.DIVIDEND_REWRITE_MARKETS:
            return None
        return getattr(self, f"DIVIDEND_REWRITE_MAX_TICKERS_{market}", None)

    @field_validator("ALERT_WEBHOOK_ALLOWED_TARGETS")
    @classmethod
    def _exact_targets_only(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for raw in value:
            item = raw.strip().lower()
            if not item:
                continue
            if any(ch in item for ch in "*/:@?# ,") and not _is_ip(item):
                raise ValueError(
                    f"ALERT_WEBHOOK_ALLOWED_TARGETS entry {raw!r} must be an exact host or IP "
                    "(no wildcards, CIDR, ports or URLs)"
                )
            out.append(item)
        return out

    @field_validator(
        "CORS_ORIGINS",
        "ACTIVE_EXCHANGES",
        "MA_WINDOWS",
        "ALERT_WEBHOOK_ALLOWED_TARGETS",
        "DIVIDEND_REWRITE_MARKETS",
        mode="before",
    )
    @classmethod
    def _split_lists(cls, value: Any) -> Any:
        return _parse_list(value)

    @field_validator("MARKET_FEE_PROFILES", mode="before")
    @classmethod
    def _parse_fee_profiles(cls, value: Any) -> Any:
        if isinstance(value, str):
            text = value.strip()
            return json.loads(text) if text else {}
        return value

    @field_validator("MARKET_FEE_PROFILES")
    @classmethod
    def _check_fee_profiles(cls, value: dict[str, str]) -> dict[str, str]:
        from app.markets import validate_fee_overrides

        return validate_fee_overrides(value)

    @field_validator("MARKET_BAR_FINAL_AFTER", mode="before")
    @classmethod
    def _parse_bar_cutoffs(cls, value: Any) -> Any:
        if isinstance(value, str):
            text = value.strip()
            value = json.loads(text) if text else {}
        if isinstance(value, dict):
            return {**DEFAULT_MARKET_BAR_FINAL_AFTER, **value}
        return value

    @field_validator("MARKET_BAR_FINAL_AFTER")
    @classmethod
    def _check_bar_cutoffs(cls, value: dict[str, str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for market, raw in value.items():
            try:
                time.fromisoformat(raw)
            except ValueError as exc:
                raise ValueError(f"MARKET_BAR_FINAL_AFTER[{market}]: {raw!r} is not HH:MM") from exc
            out[market.strip().upper()] = raw
        return out

    @field_validator("MARKET_HOLIDAYS", mode="before")
    @classmethod
    def _parse_holidays(cls, value: Any) -> Any:
        if isinstance(value, str):
            text = value.strip()
            value = json.loads(text) if text else {}
        if isinstance(value, dict):
            return {str(k).strip().upper(): v for k, v in value.items()}
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def _explicit_driver(cls, value: str) -> str:
        return _normalize_database_url(value)


settings = Settings()
