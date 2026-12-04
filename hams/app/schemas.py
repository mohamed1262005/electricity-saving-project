"""
schemas.py - the JSON formats the API accepts and returns (Pydantic).

Pydantic turns incoming JSON into Python objects and checks its basic shape.

IMPORTANT DESIGN CHOICE: the three value fields are declared as `Any` on
purpose. If we declared `voltage: float`, Pydantic would reject a reading
such as {"voltage": "abc"} with an automatic 422 error BEFORE our code runs,
and the reading would be lost. The video says the opposite: a reading with a
problem must be kept and flagged. So Pydantic only checks that the body is a
JSON object, and our own code (services.py) checks the values.
"""
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_serializer

Status = Literal["complete", "incomplete", "invalid"]


class ReadingIn(BaseModel):
    """What the device sends: POST /readings"""

    # extra="allow": unknown extra fields do not cause an error. They are kept
    # in raw_payload but otherwise ignored.
    model_config = ConfigDict(
        extra="allow",
        json_schema_extra={
            "examples": [{"time": "02:05:03", "current": 2.0, "voltage": 228}]
        },
    )

    time: Any = Field(default=None, description='Time of day "HH:MM:SS"')
    current: Any = Field(default=None, description="Current (a number)")
    voltage: Any = Field(default=None, description="Voltage (a number)")


class ReadingOut(BaseModel):
    """What the server returns and broadcasts for every stored reading."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    received_at: datetime
    time: Optional[str]
    current: Optional[float]
    voltage: Optional[float]
    status: Status
    missing_fields: list[str]
    warnings: list[str]
    raw_payload: Optional[str]

    @field_serializer("received_at")
    def _received_at_as_utc(self, value: datetime) -> str:
        # SQLite drops the timezone, so we put "UTC" back when sending it out.
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
