import ipaddress
import json
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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
    # Today's daily bar is only stored after this local time in Asia/Jakarta (WIB, UTC+7).
    # The IDX closing auction and post-trading end before this; the margin covers feed delay.
    SYNC_BAR_FINAL_AFTER: str = "17:00"
    # A job still `pending` this long after creation, with no worker holding its lock,
    # is treated as abandoned.
    SYNC_PENDING_GRACE_SECONDS: int = 300
    # Refresh tickers.name/sector/industry and today's key_metrics row from the data source
    # after a ticker's prices (one extra request per synced ticker; failures never fail a ticker).
    SYNC_COMPANY_INFO: bool = True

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

    @field_validator("DATABASE_URL")
    @classmethod
    def _explicit_driver(cls, value: str) -> str:
        return _normalize_database_url(value)


settings = Settings()
