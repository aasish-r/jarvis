"""Pydantic request/response models for the notes domain."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.domains.notes.models import Note, NoteList


class NoteListCreate(BaseModel):
    name: str = Field(max_length=200)
    description: str = ""


class NoteListUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None


class NoteListTaskLink(BaseModel):
    task_id: str


class NoteCreate(BaseModel):
    list_id: str
    title: str = Field(max_length=500)
    body: str = ""
    url: str | None = None
    is_favourite: bool = False
    tags: list[str] = Field(default_factory=list)


class NoteUpdate(BaseModel):
    list_id: str | None = None
    title: str | None = Field(default=None, max_length=500)
    body: str | None = None
    url: str | None = None
    is_favourite: bool | None = None
    tags: list[str] | None = None


class LinkedTaskSummary(BaseModel):
    id: str
    title: str


class NoteListResponse(BaseModel):
    id: str
    name: str
    description: str
    note_count: int
    linked_tasks: list[LinkedTaskSummary]
    created_at: datetime
    updated_at: datetime


class NoteResponse(BaseModel):
    id: str
    list_id: str
    list_name: str
    title: str
    body: str
    url: str | None = None
    is_favourite: bool
    tags: list[str]
    comment_count: int = 0
    created_at: datetime
    updated_at: datetime


class TagSummary(BaseModel):
    tag: str
    count: int


def serialize_note_list(note_list: NoteList, note_count: int, linked_tasks) -> NoteListResponse:
    """Build a ``NoteListResponse`` from a row plus its computed aggregates."""
    return NoteListResponse(
        id=note_list.id,
        name=note_list.name,
        description=note_list.description,
        note_count=note_count,
        linked_tasks=[LinkedTaskSummary(id=task.id, title=task.title) for task in linked_tasks],
        created_at=note_list.created_at,
        updated_at=note_list.updated_at,
    )


def serialize_note(note: Note, list_name: str, comment_count: int = 0) -> NoteResponse:
    """Build a ``NoteResponse`` from a row, its list name, and its comment count."""
    return NoteResponse(
        id=note.id,
        list_id=note.list_id,
        list_name=list_name,
        title=note.title,
        body=note.body,
        url=note.url,
        is_favourite=note.is_favourite,
        tags=list(note.tags or []),
        comment_count=comment_count,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )
