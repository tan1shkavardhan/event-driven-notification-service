from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    event_id: str = Field(
        min_length=1,
        max_length=150
    )

    event_type: str = Field(
        min_length=1,
        max_length=150,
        pattern=r"^[a-zA-Z0-9_.-]+$"
    )

    payload: dict[str, Any]


class EventResponse(BaseModel):
    event_id: str
    event_type: str
    status: str
    received_at: datetime

    model_config = ConfigDict(from_attributes=True)