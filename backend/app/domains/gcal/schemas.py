"""Pydantic schemas for the GCal domain (Phase 8)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class GCalConnectionStatus(BaseModel):
    """Drives the reauth banner / settings panel state."""

    status: Literal["active", "reauth_required", "revoked", "disconnected"]
    email: str | None = None
    connected_at: datetime | None = None
    last_pinged_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class GCalCalendarResponse(BaseModel):
    """One row in the multi-calendar picker."""

    id: str
    summary: str
    access_role: str
    is_primary: bool
    background_color: str | None = None
    selected: bool

    model_config = ConfigDict(from_attributes=True)


class GCalCalendarSelection(BaseModel):
    """Request body for ``PUT /api/gcal/calendars/selection``."""

    calendar_ids: list[str]


class GCalEventResponse(BaseModel):
    """Normalized event shape returned by ``list_events_for_day``."""

    id: str
    calendar_id: str
    summary: str
    start_dt: datetime | date
    end_dt: datetime | date
    all_day: bool
    status: str = "confirmed"
