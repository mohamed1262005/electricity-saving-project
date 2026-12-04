"""
models.py - the shape of the database table (SQLAlchemy).

One row = one reading received from the device. Following the video, a
reading with a problem is NEVER deleted and NEVER modified: it is stored
exactly as received and only FLAGGED through the `status` and `warnings`
columns.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Reading(Base):
    __tablename__ = "readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # When the SERVER received it (UTC). Not the device's time.
    received_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)

    # The three values from the video. Each can be NULL when it was missing
    # (or was not a real number / text, see raw_payload for the original).
    time: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)   # "02:05:03"
    current: Mapped[Optional[float]] = mapped_column(Float, nullable=True)   # amperes
    voltage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)   # volts

    # Used for the "is the time newer than the one before?" check.
    time_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # seconds since 00:00:00
    time_ok: Mapped[bool] = mapped_column(Boolean, default=False)  # did the time pass the check?

    # "complete" | "incomplete" | "invalid"
    status: Mapped[str] = mapped_column(String(16), index=True)
    missing_fields: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)

    # The exact JSON the device sent, untouched.
    raw_payload: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
