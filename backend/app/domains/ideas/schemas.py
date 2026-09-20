"""Pydantic request/response models for the ideas domain."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.domains.ideas.models import Idea, IdeaList


class IdeaListCreate(BaseModel):
    name: str = Field(max_length=200)
    description: str = ""


class IdeaListUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None


class IdeaListTaskLink(BaseModel):
    task_id: str


class IdeaCreate(BaseModel):
    list_id: str
    title: str = Field(max_length=500)
    note: str = ""
    url: str | None = None
    is_favourite: bool = False


class IdeaUpdate(BaseModel):
    list_id: str | None = None
    title: str | None = Field(default=None, max_length=500)
    note: str | None = None
    url: str | None = None
    is_favourite: bool | None = None


class LinkedTaskSummary(BaseModel):
    id: str
    title: str


class IdeaListResponse(BaseModel):
    id: str
    name: str
    description: str
    idea_count: int
    linked_tasks: list[LinkedTaskSummary]
    created_at: datetime
    updated_at: datetime


class IdeaResponse(BaseModel):
    id: str
    list_id: str
    list_name: str
    title: str
    note: str
    url: str | None = None
    is_favourite: bool
    created_at: datetime
    updated_at: datetime


def serialize_idea_list(idea_list: IdeaList, idea_count: int, linked_tasks) -> IdeaListResponse:
    """Build an ``IdeaListResponse`` from a row plus its computed aggregates."""
    return IdeaListResponse(
        id=idea_list.id,
        name=idea_list.name,
        description=idea_list.description,
        idea_count=idea_count,
        linked_tasks=[LinkedTaskSummary(id=task.id, title=task.title) for task in linked_tasks],
        created_at=idea_list.created_at,
        updated_at=idea_list.updated_at,
    )


def serialize_idea(idea: Idea, list_name: str) -> IdeaResponse:
    """Build an ``IdeaResponse`` from a row and its owning list's name."""
    return IdeaResponse(
        id=idea.id,
        list_id=idea.list_id,
        list_name=list_name,
        title=idea.title,
        note=idea.note,
        url=idea.url,
        is_favourite=idea.is_favourite,
        created_at=idea.created_at,
        updated_at=idea.updated_at,
    )
