"""Persisted evaluation status for versioned price corrections (#350)."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import CheckConstraint, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

CORRECTION_STATUS_VALUES = ("applied", "obsolete", "uncovered")


class PriceCorrectionStatus(Base):
    __tablename__ = "price_correction_status"

    correction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    checked_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{v}'" for v in CORRECTION_STATUS_VALUES) + ")",
            name="status_valid",
        ),
    )
