"""Pydantic schemas for the guidelines domain."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_DOW_CANONICAL = "MTWTFSS"


def _validate_dow_mask(value: str) -> str:
    """7-char string in fixed MTWTFSS order; ``-`` for off-days."""
    if not isinstance(value, str) or len(value) != 7:
        raise ValueError("dow_mask must be 7 characters")
    for idx, char in enumerate(value):
        if char != "-" and char != _DOW_CANONICAL[idx]:
            raise ValueError(
                f"dow_mask[{idx}] must be '{_DOW_CANONICAL[idx]}' or '-', got '{char}'"
            )
    return value


class GuidelineCreate(BaseModel):
    """Create payload for text-first guidelines."""

    text: str = Field(min_length=3)
    is_hard: bool = False
    dow_mask: str = "MTWTFSS"
    model_config = ConfigDict(extra="forbid")

    @field_validator("dow_mask")
    @classmethod
    def _check_dow_mask(cls, v: str) -> str:
        return _validate_dow_mask(v)


class GuidelineUpdate(BaseModel):
    """Partial PATCH payload — every field optional; uses model_dump(exclude_unset=True)."""

    text: str | None = Field(default=None, min_length=3)
    is_hard: bool | None = None
    dow_mask: str | None = None
    status: Literal["active", "archived"] | None = None
    model_config = ConfigDict(extra="forbid")

    @field_validator("dow_mask")
    @classmethod
    def _check_dow_mask(cls, v: str | None) -> str | None:
        if v is None:
            return v
        return _validate_dow_mask(v)


class GuidelineResponse(BaseModel):
    """Response schema — mirrors ORM fields and exposes plain text for the UI."""

    id: str
    user_id: str
    kind: str
    text: str
    is_hard: bool
    dow_mask: str
    status: str
    params: dict
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
