"""
config.py - every setting of the project lives here, in one place.

Each setting has a default value, and can be overridden with an
environment variable (handy for testing, no code change needed).

IMPORTANT: the video says the server must check that "the voltage is
reasonable" but it does NOT give any numbers. The voltage limits below are
therefore a TEMPORARY ASSUMPTION (the sample voltage in the video is 228 V,
so 180-260 V is a plausible mains range). Change them to your real values.
"""
import os
from dataclasses import dataclass
from pathlib import Path

# The folder that contains the "app" folder (the project root).
BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    # Where the SQLite database file is stored. By default: readings.db in the
    # project root, no matter from which folder you start the server.
    database_url: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'readings.db').as_posix()}"
    )

    # --- "Is the voltage reasonable?" (TEMPORARY ASSUMPTION, see above) ---
    voltage_min: float = float(os.getenv("VOLTAGE_MIN", "180"))
    voltage_max: float = float(os.getenv("VOLTAGE_MAX", "260"))

    # --- Midnight rollover (NOT in the video, my own safety addition) ---
    # The device sends only a time of day (02:05:03), with no date. At midnight
    # 23:59:59 is followed by 00:00:00, which would look "older" and every
    # reading of the new day would be flagged for the next 24 hours.
    # So: if the new time is at least this many seconds EARLIER than the
    # previous good one, we treat it as a new day. 43200 = 12 hours.
    # Set to 0 to switch this off and use the strict rule only.
    midnight_rollover_gap_seconds: int = int(
        os.getenv("MIDNIGHT_ROLLOVER_GAP_SECONDS", "43200")
    )


settings = Settings()
