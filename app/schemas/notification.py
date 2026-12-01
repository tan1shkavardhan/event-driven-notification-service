import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from typing import Literal

class NotificationItem(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    body: str
    channel: str
    status: str
    is_read: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    notifications: list[NotificationItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class UnreadCountResponse(BaseModel):
    unread_count: int





class NotificationPreferenceItem(BaseModel):
    channel: Literal["IN_APP", "EMAIL"]
    is_enabled: bool


class NotificationPreferencesResponse(BaseModel):
    preferences: list[NotificationPreferenceItem]


class NotificationPreferenceUpdate(BaseModel):
    channel: Literal["IN_APP", "EMAIL"]
    is_enabled: bool