"""Known index rows the sync worker can create itself (#142).

``python -m app.sync init-index --index US_ETF`` creates the row with the right market defaults
(exchange, currency, timezone, asset class) so ops never has to hand-type them. An existing row
is never changed: a mismatch is reported and the command exits non-zero.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.markets import exchange_defaults
from app.models import Index


@dataclass(frozen=True)
class IndexPreset:
    code: str
    name: str
    exchange: str
    asset_class: str = "equity"


INDEX_PRESETS: dict[str, IndexPreset] = {
    p.code: p
    for p in (
        IndexPreset("JCI", "Jakarta Composite Index", "IDX"),
        IndexPreset("SP500", "S&P 500", "US"),
        IndexPreset("NDX", "Nasdaq-100", "US"),
        IndexPreset("US_ETF", "US ETFs", "US", "etf"),
        IndexPreset("STI", "Straits Times Index", "SGX"),
        IndexPreset("HSI", "Hang Seng Index", "HKEX"),
        IndexPreset("N225", "Nikkei 225", "TSE"),
        IndexPreset("KLCI", "FTSE Bursa Malaysia KLCI", "KLSE"),
    )
}


@dataclass(frozen=True)
class EnsureResult:
    code: str
    created: bool
    mismatches: tuple[str, ...] = ()


def preset_fields(preset: IndexPreset) -> dict[str, str]:
    market = exchange_defaults(preset.exchange)
    if market is None:  # pragma: no cover - presets only name known exchanges
        raise ValueError(f"unknown exchange {preset.exchange}")
    return {
        "name": preset.name,
        "yfinance_suffix": market.yfinance_suffix,
        "exchange": market.code,
        "currency": market.currency,
        "timezone": market.timezone,
        "asset_class": preset.asset_class,
    }


def ensure_index(db: Session, code: str) -> EnsureResult:
    """Create the preset index row if missing; compare an existing row without changing it."""
    key = code.strip().upper()
    preset = INDEX_PRESETS.get(key)
    if preset is None:
        known = ", ".join(sorted(INDEX_PRESETS))
        raise ValueError(f"no preset for index {code!r}; known: {known}")
    fields = preset_fields(preset)
    existing = db.scalar(select(Index).where(Index.code == key))
    if existing is None:
        db.add(Index(code=key, is_active=True, **fields))
        db.commit()
        return EnsureResult(key, created=True)
    mismatches = tuple(
        f"{name}={getattr(existing, name)!r} (preset {want!r})"
        for name, want in fields.items()
        if name != "name" and getattr(existing, name) != want
    )
    return EnsureResult(key, created=False, mismatches=mismatches)
