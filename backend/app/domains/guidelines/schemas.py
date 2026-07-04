"""Pydantic schemas for the guidelines domain.

This module establishes the **discriminated-union pattern** for kind-driven JSON
``params`` columns (CONTEXT D-01). Future kinds (e.g. ``frequency_budget``)
should reuse this convention: define a ``BaseModel`` with a ``kind: Literal["..."]``
field, then add the model to the ``GuidelineParams`` Annotated union.

Locked decisions:
  - D-03: TimeBudgetParams shape = {category, target_minutes, period}
  - D-04: RuleParams per-type required fields
  - D-05: dow_mask = 7-char string in MTWTFSS order, ``-`` for off-days
  - D-06: TimeBudgetParams.category Literal values MUST match
          ``app/ai/task_parser.py`` EFFORT_CATEGORIES (Phase 11 alignment)
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# LOCKED: must equal task_parser.py EFFORT_CATEGORIES (D-06).
# If you change this, also update backend/app/ai/task_parser.py:22 and
# frontend/src/components/QuickAddModal.tsx EFFORT_CATEGORIES — Phase 11
# sums tasks.effort_category minutes against these targets.
EFFORT_CATEGORIES = ("deep_work", "errand", "admin", "creative", "social", "exercise")

_DOW_CANONICAL = "MTWTFSS"


def _validate_hhmm(value: str, field_name: str) -> str:
    """Parse and validate an HH:MM 24-hour time string. Raise ValueError on failure."""
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ValueError(f"{field_name} must be in HH:MM format")
    try:
        hh = int(value[0:2])
        mm = int(value[3:5])
    except ValueError as exc:
        raise ValueError(f"{field_name} must be in HH:MM format") from exc
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"{field_name} must be a valid 24h time")
    return value


class TimeBudgetParams(BaseModel):
    """time_budget kind params: category + target + period (CONTEXT D-03/D-06)."""

    kind: Literal["time_budget"] = "time_budget"
    category: Literal["deep_work", "errand", "admin", "creative", "social", "exercise"]
    target_minutes: int = Field(gt=0)
    period: Literal["daily", "weekly"]


class RuleParams(BaseModel):
    """rule kind params: type + per-type-required time fields (CONTEXT D-04)."""

    kind: Literal["rule"] = "rule"
    type: Literal["no_meetings_before", "no_meetings_after", "protect_block"]
    start_time: str | None = None
    end_time: str | None = None

    @model_validator(mode="after")
    def _check_per_type_required(self) -> "RuleParams":
        # D-04: per-type field requirements
        if self.type == "no_meetings_before" and self.end_time is None:
            raise ValueError("no_meetings_before requires end_time")
        if self.type == "no_meetings_after" and self.start_time is None:
            raise ValueError("no_meetings_after requires start_time")
        if self.type == "protect_block" and (self.start_time is None or self.end_time is None):
            raise ValueError("protect_block requires both start_time and end_time")

        # Validate any provided time strings.
        if self.start_time is not None:
            _validate_hhmm(self.start_time, "start_time")
        if self.end_time is not None:
            _validate_hhmm(self.end_time, "end_time")

        # protect_block: end > start
        if self.type == "protect_block" and self.start_time and self.end_time:
            sh, sm = int(self.start_time[0:2]), int(self.start_time[3:5])
            eh, em = int(self.end_time[0:2]), int(self.end_time[3:5])
            if (eh, em) <= (sh, sm):
                raise ValueError("End time must be after start time")
        return self


class GenericParams(BaseModel):
    """generic kind params: free text."""

    kind: Literal["generic"] = "generic"
    text: str = Field(min_length=3)


GuidelineParams = Annotated[
    TimeBudgetParams | RuleParams | GenericParams,
    Field(discriminator="kind"),
]


def _validate_dow_mask(value: str) -> str:
    """D-05: 7-char string in fixed MTWTFSS order; ``-`` for off-days."""
    if not isinstance(value, str) or len(value) != 7:
        raise ValueError("dow_mask must be 7 characters")
    for idx, char in enumerate(value):
        if char != "-" and char != _DOW_CANONICAL[idx]:
            raise ValueError(
                f"dow_mask[{idx}] must be '{_DOW_CANONICAL[idx]}' or '-', got '{char}'"
            )
    return value


class GuidelineCreate(BaseModel):
    """Create payload — kind discriminator must equal params.kind (D-01)."""

    kind: Literal["time_budget", "rule", "generic"]
    params: GuidelineParams
    is_hard: bool = False
    dow_mask: str = "MTWTFSS"

    @field_validator("dow_mask")
    @classmethod
    def _check_dow_mask(cls, v: str) -> str:
        return _validate_dow_mask(v)

    @model_validator(mode="after")
    def _check_kind_matches_params(self) -> "GuidelineCreate":
        if self.params.kind != self.kind:
            raise ValueError(
                f"params.kind '{self.params.kind}' does not match top-level kind '{self.kind}'"
            )
        return self


class GuidelineUpdate(BaseModel):
    """Partial PATCH payload — every field optional; uses model_dump(exclude_unset=True)."""

    kind: Literal["time_budget", "rule", "generic"] | None = None
    params: GuidelineParams | None = None
    is_hard: bool | None = None
    dow_mask: str | None = None
    status: Literal["active", "archived"] | None = None

    @field_validator("dow_mask")
    @classmethod
    def _check_dow_mask(cls, v: str | None) -> str | None:
        if v is None:
            return v
        return _validate_dow_mask(v)

    @model_validator(mode="after")
    def _check_kind_matches_params(self) -> "GuidelineUpdate":
        # Changing kind without supplying matching params would corrupt the row:
        # top-level kind would shift while params stayed shaped for the old kind.
        # Force the caller to supply both together.
        if self.kind is not None and self.params is None:
            raise ValueError("Cannot change kind without providing matching params")
        # When both are supplied, they must agree.
        if self.kind is not None and self.params is not None and self.params.kind != self.kind:
            raise ValueError(
                f"params.kind '{self.params.kind}' does not match top-level kind '{self.kind}'"
            )
        return self


class GuidelineResponse(BaseModel):
    """Response schema — mirrors ORM fields. ``params`` is rendered as a plain dict."""

    id: str
    user_id: str
    kind: str
    is_hard: bool
    dow_mask: str
    status: str
    params: dict
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
