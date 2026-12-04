"""
services.py - the business logic: the "check" step of the video.

The video describes four steps: 1) receive  2) check  3) store  4) send live.
This file contains step 2 (evaluate_reading) and step 3 (process_reading).

The three checks from the video:
  1. "3 numbers present"            -> missing fields   -> status "incomplete"
  2. "time newer than the one before" -> time order      -> status "invalid"
  3. "voltage reasonable"           -> voltage range    -> status "invalid"

If there is a problem the reading is FLAGGED, never deleted, never modified.
"""
import json
import math
import re
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings, settings as default_settings
from .models import Reading
from .schemas import ReadingIn

REQUIRED_FIELDS = ("time", "current", "voltage")
_TIME_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})$")


@dataclass
class Evaluation:
    """The result of checking one reading."""

    time: Optional[str]
    current: Optional[float]
    voltage: Optional[float]
    time_seconds: Optional[int]
    time_ok: bool
    status: str
    missing_fields: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------- helpers
def parse_time_of_day(value) -> Optional[int]:
    """"02:05:03" -> 7503 (seconds since midnight). Returns None if invalid."""
    if not isinstance(value, str):
        return None
    match = _TIME_RE.match(value.strip())
    if not match:
        return None
    hours, minutes, seconds = (int(part) for part in match.groups())
    if hours > 23 or minutes > 59 or seconds > 59:
        return None
    return hours * 3600 + minutes * 60 + seconds


def is_number(value) -> bool:
    """True for a real finite number. (bool is excluded: True is not 1.0 here.)"""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _time_order_problem(new: int, previous: int, rollover_gap: int) -> Optional[str]:
    """Return a message if `new` is NOT newer than `previous`, else None."""
    if new > previous:
        return None
    if rollover_gap > 0 and previous - new >= rollover_gap:
        return None  # looks like a new day (midnight passed)
    if new == previous:
        return "is the same as the previous good reading (it must be newer)"
    return "is older than the previous good reading (it must be newer)"


# ------------------------------------------------- step 2: check a reading
def evaluate_reading(
    data: dict, previous_time_seconds: Optional[int], cfg: Settings = default_settings
) -> Evaluation:
    """
    Check one reading. This function only THINKS, it does not touch the
    database, so it is easy to test.

    `data` is what the device sent, `previous_time_seconds` is the time of
    the previous good reading (or None if there is none yet).
    """
    raw_time = data.get("time")
    raw_current = data.get("current")
    raw_voltage = data.get("voltage")

    warnings: list[str] = []
    problems: list[str] = []  # real violations => status "invalid"

    # Check 1: are all 3 numbers present? (absent or null = missing)
    missing = [name for name in REQUIRED_FIELDS if data.get(name) is None]
    if missing:
        warnings.append("Missing fields: " + ", ".join(missing))

    # Check 2: is the time valid and newer than the one before?
    time_seconds = None
    time_ok = False
    if raw_time is not None:
        time_seconds = parse_time_of_day(raw_time)
        if time_seconds is None:
            problems.append(f"time {raw_time!r} is not a valid HH:MM:SS time of day")
        elif previous_time_seconds is not None:
            order_problem = _time_order_problem(
                time_seconds, previous_time_seconds, cfg.midnight_rollover_gap_seconds
            )
            if order_problem:
                problems.append(f"time {raw_time} {order_problem}")
            else:
                time_ok = True
        else:
            time_ok = True  # first reading ever: nothing to compare with

    # current must be a number (the video gives it no range)
    if raw_current is not None and not is_number(raw_current):
        problems.append(f"current {raw_current!r} is not a number")

    # Check 3: is the voltage reasonable?
    if raw_voltage is not None:
        if not is_number(raw_voltage):
            problems.append(f"voltage {raw_voltage!r} is not a number")
        elif not (cfg.voltage_min <= raw_voltage <= cfg.voltage_max):
            problems.append(
                f"voltage {raw_voltage} is outside the allowed range "
                f"{cfg.voltage_min}-{cfg.voltage_max}"
            )

    warnings.extend(problems)
    if problems:
        status = "invalid"
    elif missing:
        status = "incomplete"
    else:
        status = "complete"

    return Evaluation(
        time=raw_time if isinstance(raw_time, str) else None,
        current=float(raw_current) if is_number(raw_current) else None,
        voltage=float(raw_voltage) if is_number(raw_voltage) else None,
        time_seconds=time_seconds,
        time_ok=time_ok,
        status=status,
        missing_fields=missing,
        warnings=warnings,
    )


# ------------------------------------- step 3: check, then store (database)
def get_previous_time_seconds(db: Session) -> Optional[int]:
    """
    The time we compare a new reading against: the time of the MOST RECENT
    stored reading whose own time passed the time check (time_ok = True).

    Readings that were flagged for their time are skipped, so one wrong
    timestamp cannot make all the following good readings look wrong.
    Because it is read from the database, it survives a server restart.
    """
    return db.scalar(
        select(Reading.time_seconds)
        .where(Reading.time_ok.is_(True))
        .order_by(Reading.id.desc())
        .limit(1)
    )


def process_reading(
    db: Session, payload: ReadingIn, cfg: Settings = default_settings
) -> Reading:
    """Check a reading, store it (whatever its status) and return the row."""
    data = payload.model_dump(exclude_unset=True)  # exactly what was sent
    evaluation = evaluate_reading(data, get_previous_time_seconds(db), cfg)

    reading = Reading(
        time=evaluation.time,
        current=evaluation.current,
        voltage=evaluation.voltage,
        time_seconds=evaluation.time_seconds,
        time_ok=evaluation.time_ok,
        status=evaluation.status,
        missing_fields=evaluation.missing_fields,
        warnings=evaluation.warnings,
        raw_payload=json.dumps(data, ensure_ascii=False),
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return reading
