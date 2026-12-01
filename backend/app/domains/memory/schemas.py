"""Pydantic schemas for the memory domain."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.json_schema import SkipJsonSchema

MemoryCategory = Literal["person", "schedule", "preference", "home", "money", "other", "private"]
# What a create or edit may set: ``private`` is written only through
# ``memory/private.py`` (``PUT /api/memories/private``), never by a plain edit.
EditableMemoryCategory = Literal["person", "schedule", "preference", "home", "money", "other"]
# The private-fact vocabulary (#543); mirrors ``models.PRIVATE_FIELDS``.
PrivateField = Literal[
    "first_name",
    "last_name",
    "date_of_birth",
    "pan",
    "mobile",
    "card_last4",
    "customer_id",
    "statement_password",
]
MemoryStatus = Literal["active", "forgotten"]
# When a memory reaches the model (ADR-0060); mirrors ``models.MEMORY_DOMAINS``.
MemoryDomain = Literal["everywhere", "planning", "money", "health", "food", "looked_up"]
# The display label; mirrors ``models.MEMORY_KINDS``. ``private`` is set only by
# ``memory/private.py``, so a create or edit offers the other four.
MemoryKind = Literal["fact", "preference", "rule", "lesson", "private"]
EditableMemoryKind = Literal["fact", "preference", "rule", "lesson"]
MemorySource = Literal["user_stated", "journal_extracted", "finance_note"]

_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _normalize_text(value: str) -> str:
    """Collapse whitespace; the stored text is the canonical single-space form."""
    return " ".join(value.split())


class MemorySchedule(BaseModel):
    """Weekly recurrence attached to a fact: ``weekdays`` (Mon=0) + optional local ``time``.

    Weekdays alone are valid (#552): a rule that applies Monday to Friday has no time.
    """

    weekdays: list[int] = Field(min_length=1, max_length=7)
    # Optional; the null branch is left out of the JSON schema so the tool surface
    # the model reads stays as small as before (leaving it out means "no time").
    time: str | SkipJsonSchema[None] = None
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
    def _check_time(cls, value: str | None) -> str | None:
        if value is not None and not _TIME_PATTERN.match(value):
            raise ValueError("time must be a 24-hour HH:MM string")
        return value


class MemoryCreate(BaseModel):
    """A new memory. ``domain`` and ``kind`` default from ``category`` when left out."""

    text: str = Field(min_length=1, max_length=500)
    category: EditableMemoryCategory = "other"
    schedule: MemorySchedule | None = None
    domain: MemoryDomain | None = None
    kind: EditableMemoryKind | None = None
    # The owner's own words the memory came from.
    source_quote: str | None = Field(default=None, max_length=1000)
    model_config = ConfigDict(extra="forbid")

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        value = _normalize_text(value)
        if not value:
            raise ValueError("text must not be blank")
        return value


class MemoryUpdate(BaseModel):
    """Partial edit. ``schedule: null`` explicitly clears a recurrence.

    Changing ``domain`` moves the memory to another group; moving into ``everywhere``
    when it already holds ``EVERYWHERE_LIMIT`` memories is refused (400).
    """

    text: str | None = Field(default=None, min_length=1, max_length=500)
    category: EditableMemoryCategory | None = None
    schedule: MemorySchedule | None = None
    domain: MemoryDomain | None = None
    kind: EditableMemoryKind | None = None
    source_quote: str | None = Field(default=None, max_length=1000)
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


class PrivateFactInfo(BaseModel):
    """What a read says about a private fact: which one, and that it is set. Never a value."""

    field: PrivateField
    scope: str | None = None
    # Non-secret display label ("Date of birth", "HDFC Regalia card").
    scope_label: str
    set: bool = True


class PrivateFactPut(BaseModel):
    """``PUT /api/memories/private``: replace (or set) one private fact.

    ``repr`` hides the value so a validation log or traceback can never carry it.
    """

    field: PrivateField
    scope: str | None = Field(default=None, max_length=80)
    value: str = Field(min_length=1, max_length=128, repr=False)
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class PrivateFactReveal(BaseModel):
    """``POST /api/memories/{memory_id}/reveal`` (#547): one private fact's value.

    Only for the owner's own screen: the route answers ``Cache-Control: no-store``,
    no capability can call it, and ``repr`` hides the value so no log or traceback
    carries it.
    """

    value: str = Field(repr=False)


class MemoryResponse(BaseModel):
    id: str
    text: str
    category: MemoryCategory
    domain: MemoryDomain
    kind: MemoryKind
    schedule: dict | None
    source: MemorySource
    source_quote: str | None = None
    source_ref_type: str | None = None
    source_ref_id: str | None = None
    status: MemoryStatus
    created_at: datetime
    updated_at: datetime
    forgotten_at: datetime | None = None
    # Derived on read from ``schedule`` + the user's local clock; never stored.
    next_occurrence: datetime | None = None
    # Set only for ``category == "private"`` (#543): the field and its label, never
    # the value. ``value_encrypted`` is not a response field.
    private: PrivateFactInfo | None = None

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
