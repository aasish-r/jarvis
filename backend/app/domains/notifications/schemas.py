from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class NotificationChannelOut(BaseModel):
    id: str
    kind: str
    platform: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class EnrollChannelIn(BaseModel):
    kind: Literal["web_push", "fcm"]
    token: str = Field(..., min_length=1)
    platform: str | None = None


class NotificationOut(BaseModel):
    id: str
    kind: str
    payload: dict
    deep_link: str | None = None
    send_at: datetime
    status: Literal["pending", "sent", "failed", "cancelled"]
    ref_id: str | None = None
    sent_at: datetime | None = None

    model_config = {"from_attributes": True}


class InAppNotification(BaseModel):
    id: str
    kind: str
    title: str
    body: str
    deep_link: str | None = None
    created_at: datetime
    read_at: datetime | None = None


class VapidPublicKeyOut(BaseModel):
    public_key: str
