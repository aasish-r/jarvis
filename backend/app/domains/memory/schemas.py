"""Pydantic schemas for the memory domain."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MemoryCategory = Literal["person", "schedule", "preference", "home", "money", "other"]
MemoryStatus = Literal["active", "forgotten"]
MemorySource = Literal["user_stated", "journal_extracted", "finance_note"]

_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _normalize_text(value: str) -> str:
    """Collapse whitespace; the stored text is the canonical single-space form."""
    return " ".join(value.split())


class MemorySchedule(BaseModel):
    """Weekly recurrence attached to a fact: ``weekdays`` (Mon=0) + local ``time``."""

    weekdays: list[int] = Field(min_length=1, max_length=7)
    time: str
    duration_minutes: int | None = Field(default=None, ge=1)
    model_config = ConfigDict(extra="forbid")

    @field_validator("weekdays")
    @classmethod
    def _check_weekdays(cls, value: list[int]) -> list[int]:
        if any(day < 0 or day > 6 for day in value):
            raise ValueError("weekdays must be day numbers 0 (Mon) to 6 (Sun)")
        return sorted(set(value))

    @field_validator("time")
    @classmethod
    def _check_time(cls, value: str) -> str:
        if not _TIME_PATTERN.match(value):
            raise ValueError("time must be a 24-hour HH:MM string")
        return value


class MemoryCreate(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    category: MemoryCategory = "other"
    schedule: MemorySchedule | None = None
    model_config = ConfigDict(extra="forbid")

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        value = _normalize_text(value)
        if not value:
            raise ValueError("text must not be blank")
        return value


class MemoryUpdate(BaseModel):
    """Partial edit. ``schedule: null`` explicitly clears a recurrence."""

    text: str | None = Field(default=None, min_length=1, max_length=500)
    category: MemoryCategory | None = None
    schedule: MemorySchedule | None = None
    model_config = ConfigDict(extra="forbid")

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = _normalize_text(value)
        if not value:
            raise ValueError("text must not be blank")
        return value


class MemoryResponse(BaseModel):
    id: str
    text: str
    category: MemoryCategory
    schedule: dict | None
    source: MemorySource
    source_ref_type: str | None = None
    source_ref_id: str | None = None
    status: MemoryStatus
    created_at: datetime
    updated_at: datetime
    forgotten_at: datetime | None = None
    # Derived on read from ``schedule`` + the user's local clock; never stored.
    next_occurrence: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class MemoryListResponse(BaseModel):
    memories: list[MemoryResponse]
    total: int
    # Mirrors the "Let Jarvis remember things" setting; facts stay visible and
    # injected when it is off.
    enabled: bool


class MemoryClearResponse(BaseModel):
    ok: bool = True
    forgotten: int
