from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EvidencePolarity = Literal["followed", "drifted", "noticed"]
LearningStatus = Literal["active", "archived"]


def _strip_required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def _clean_tags(tags: list[str]) -> list[str]:
    """Trim blanks and collapse case-insensitive duplicates, first spelling wins.

    Shared by create and update so the Assistant and the web surface store the
    same Tags for the same lesson.
    """
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        tag = raw.strip()
        key = tag.casefold()
        if not tag or key in seen:
            continue
        seen.add(key)
        cleaned.append(tag)
    return cleaned


class EvidenceCounts(BaseModel):
    followed: int = 0
    drifted: int = 0
    noticed: int = 0


class LearningCreate(BaseModel):
    title: str
    lesson: str
    trigger_pattern: str | None = None
    reframe: str | None = None
    jarvis_reminder: str | None = None
    tags: list[str] = Field(default_factory=list)

    @field_validator("title", "lesson")
    @classmethod
    def _required_text(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("tags")
    @classmethod
    def _tags(cls, tags: list[str]) -> list[str]:
        return _clean_tags(tags)


class LearningUpdate(BaseModel):
    title: str | None = None
    lesson: str | None = None
    trigger_pattern: str | None = None
    reframe: str | None = None
    jarvis_reminder: str | None = None
    tags: list[str] | None = None
    status: LearningStatus | None = None

    @field_validator("title", "lesson")
    @classmethod
    def _optional_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _strip_required(value)

    @field_validator("tags")
    @classmethod
    def _tags(cls, tags: list[str] | None) -> list[str] | None:
        if tags is None:
            return tags
        return _clean_tags(tags)


class EvidenceCreate(BaseModel):
    occurred_on: date
    polarity: EvidencePolarity
    summary: str
    quote: str | None = None
    input_source_id: str | None = None

    @field_validator("summary")
    @classmethod
    def _summary_required(cls, value: str) -> str:
        return _strip_required(value)


class EvidenceUpdate(BaseModel):
    occurred_on: date | None = None
    polarity: EvidencePolarity | None = None
    summary: str | None = None
    quote: str | None = None

    @field_validator("summary")
    @classmethod
    def _summary_required(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _strip_required(value)


class EvidenceResponse(BaseModel):
    id: str
    learning_id: str
    user_id: str
    input_source_id: str | None
    occurred_on: date
    polarity: str
    summary: str
    quote: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EvidenceWithLearningResponse(EvidenceResponse):
    """Dated evidence plus the title of the lesson it belongs to (calendar reads)."""

    learning_title: str


class LearningResponse(BaseModel):
    id: str
    user_id: str
    title: str
    lesson: str
    trigger_pattern: str | None
    reframe: str | None
    jarvis_reminder: str | None
    tags: list[str]
    status: str
    evidence_counts: EvidenceCounts = Field(default_factory=EvidenceCounts)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LearningDetailResponse(LearningResponse):
    evidence: list[EvidenceResponse] = Field(default_factory=list)
