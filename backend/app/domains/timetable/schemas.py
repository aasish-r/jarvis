"""Request/response models for the timetable HTTP surface (#195)."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.domains.timetable import schedule


class RoutineWindowIn(BaseModel):
    """One submitted window. ``source`` is server-owned (the pass declares it)."""

    kind: Literal["sleep", "work", "focus", "life", "play"]
    weekdays: list[int] = Field(min_length=1, max_length=7)
    start_time: time
    duration_minutes: int = Field(ge=1, le=schedule.MINUTES_PER_DAY)

    @field_validator("weekdays")
    @classmethod
    def weekdays_are_valid(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("weekdays must be unique")
        if any(day < 0 or day > 6 for day in value):
            raise ValueError("weekdays use 0 (Mon) .. 6 (Sun)")
        return value

    @field_validator("start_time")
    @classmethod
    def start_time_is_minute_precision(cls, value: time) -> time:
        if value.second or value.microsecond:
            raise ValueError("start_time must be minute precision")
        return value


class TimetableReplace(BaseModel):
    """The one short correction pass: the full declared set, atomically."""

    windows: list[RoutineWindowIn] = Field(min_length=1)


class RoutineWindowOut(BaseModel):
    id: str
    kind: str
    source: str
    weekdays: list[int]
    start_time: time
    duration_minutes: int


class TimetableResponse(BaseModel):
    status: Literal["not_configured", "draft_from_inference", "declared"]
    windows: list[RoutineWindowOut]


class SeedResponse(BaseModel):
    seeded: bool
    reason: Literal["seeded", "already_configured", "no_inference"]
    timetable: TimetableResponse


class FreeBlockResponse(BaseModel):
    starts_at: datetime
    ends_at: datetime
    minutes: int


class FreeDayResponse(BaseModel):
    local_date: date
    status: Literal["ok", "not_configured", "calendar_unknown", "calendar_stale"]
    calendar_status: str
    declared_minutes: int
    busy_minutes: int
    free: list[FreeBlockResponse]


class FreeBlocksResponse(BaseModel):
    timezone: str
    min_block_minutes: int
    days: list[FreeDayResponse]
