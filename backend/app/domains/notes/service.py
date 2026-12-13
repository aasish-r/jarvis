"""Domain service for note lists.

Every read and write is scoped by ``user_id``; writes declare the ``notes``
data effect so the client can reconcile its caches. No domain logic lives in
the router or the Capabilities.
"""

import logging
from datetime import UTC, datetime
from typing import TypedDict

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.comments.models import TaskComment
from app.domains.comments.service import delete_comments_for_notes
from app.domains.notes.models import Note, NoteList, NoteListTask
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

MAX_TAG_LENGTH = 50
MAX_TAGS_PER_NOTE = 20


class TagCount(TypedDict):
    tag: str
    count: int


def _clean_name(value: str | None) -> str:
    return (value or "").strip()


def _normalize_tags(tags: list[str] | None) -> list[str]:
    """Trim, drop blanks, and case-fold dedupe while keeping first-seen casing.

    Enforces the tag length and count limits, raising ``ValueError`` on
    violation (the router maps that to a 400).
    """
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in tags or []:
        tag = (raw or "").strip()
        if not tag:
            continue
        if len(tag) > MAX_TAG_LENGTH:
            raise ValueError(f"tags must be at most {MAX_TAG_LENGTH} characters")
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(tag)
    if len(normalized) > MAX_TAGS_PER_NOTE:
        raise ValueError(f"a note may carry at most {MAX_TAGS_PER_NOTE} tags")
    return normalized


async def _get_note_list_by_name(db: AsyncSession, user_id: str, name: str) -> NoteList | None:
    result = await db.execute(
        select(NoteList).where(
            NoteList.user_id == user_id,
            func.lower(NoteList.name) == _clean_name(name).lower(),
        )
    )
    return result.scalar_one_or_none()


async def _list_names_by_id(db: AsyncSession, user_id: str) -> dict[str, str]:
    result = await db.execute(select(NoteList.id, NoteList.name).where(NoteList.user_id == user_id))
    return {row[0]: row[1] for row in result.all()}


async def _attach_comment_counts(db: AsyncSession, user_id: str, notes: list[Note]) -> None:
    """Set ``note.comment_count`` for each note with one grouped query."""
    if not notes:
        return
    result = await db.execute(
        select(TaskComment.note_id, func.count(TaskComment.id))
        .where(
            TaskComment.note_id.in_([note.id for note in notes]),
            TaskComment.user_id == user_id,
        )
        .group_by(TaskComment.note_id)
    )
    counts = {note_id: int(count) for note_id, count in result.all()}
    for note in notes:
        note.comment_count = counts.get(note.id, 0)


def _note_matches(note: Note, list_name: str, query: str) -> bool:
    """Case-insensitive substring match over list name, title, body, and tags.

    The whole query is tried first; if it is not a substring, any single query
    token matching is enough.
    """
    haystacks = (
        list_name.lower(),
        note.title.lower(),
        note.body.lower(),
        " ".join(note.tags or []).lower(),
    )
    needle = query.lower()
    if any(needle in field for field in haystacks):
        return True
    tokens = [token for token in needle.split() if token]
    return any(token in field for token in tokens for field in haystacks)


async def list_note_lists(db: AsyncSession, user_id: str) -> list[NoteList]:
    result = await db.execute(
        select(NoteList)
        .where(NoteList.user_id == user_id)
        .order_by(func.lower(NoteList.name), NoteList.id)
    )
    note_lists = list(result.scalars().all())
    logger.debug("Listed note lists user=%s count=%d", user_id, len(note_lists))
    return note_lists


async def get_note_list(db: AsyncSession, user_id: str, list_id: str) -> NoteList | None:
    result = await db.execute(
        select(NoteList).where(NoteList.id == list_id, NoteList.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def resolve_note_list(db: AsyncSession, user_id: str, ref: str) -> NoteList | None:
    """Resolve a list by id or by case-insensitive name, scoped to the user."""
    if not ref:
        return None
    note_list = await get_note_list(db, user_id, ref)
    if note_list is not None:
        return note_list
    return await _get_note_list_by_name(db, user_id, ref)


async def get_or_create_note_list(db: AsyncSession, user_id: str, name: str) -> NoteList:
    clean = _clean_name(name)
    if not clean:
        raise ValueError("name is required")
    existing = await _get_note_list_by_name(db, user_id, clean)
    if existing is not None:
        return existing
    return await create_note_list(db, user_id, clean)


async def create_note_list(
    db: AsyncSession, user_id: str, name: str, description: str = ""
) -> NoteList:
    clean = _clean_name(name)
    if not clean:
        raise ValueError("name is required")
    if await _get_note_list_by_name(db, user_id, clean) is not None:
        raise ValueError("A list with that name already exists")
    note_list = NoteList(user_id=user_id, name=clean, description=description or "")
    db.add(note_list)
    await db.flush()
    write_effect(EffectResource.notes)
    logger.info("Note list created id=%s user=%s", note_list.id, user_id)
    return note_list


async def update_note_list(db: AsyncSession, list: NoteList, data: dict) -> NoteList:
    payload = dict(data)
    if "name" in payload:
        clean = _clean_name(payload["name"])
        if not clean:
            raise ValueError("name is required")
        duplicate = await db.execute(
            select(NoteList).where(
                NoteList.user_id == list.user_id,
                func.lower(NoteList.name) == clean.lower(),
                NoteList.id != list.id,
            )
        )
        if duplicate.scalar_one_or_none() is not None:
            raise ValueError("A list with that name already exists")
        payload["name"] = clean
    for key, value in payload.items():
        setattr(list, key, value)
    await db.flush()
    await db.refresh(list)
    write_effect(EffectResource.notes)
    logger.info("Note list updated id=%s user=%s", list.id, list.user_id)
    return list


async def delete_note_list(db: AsyncSession, list: NoteList) -> None:
    note_ids = (
        (
            await db.execute(
                select(Note.id).where(Note.list_id == list.id, Note.user_id == list.user_id)
            )
        )
        .scalars()
        .all()
    )
    await delete_comments_for_notes(db, list.user_id, [*note_ids])
    await db.execute(delete(Note).where(Note.list_id == list.id, Note.user_id == list.user_id))
    await db.execute(
        delete(NoteListTask).where(
            NoteListTask.list_id == list.id, NoteListTask.user_id == list.user_id
        )
    )
    await db.delete(list)
    await db.flush()
    write_effect(EffectResource.notes)
    logger.info("Note list deleted id=%s user=%s", list.id, list.user_id)


async def list_notes(
    db: AsyncSession,
    user_id: str,
    list_id: str | None = None,
    favourites_only: bool = False,
    query: str | None = None,
    tags: list[str] | None = None,
) -> list[Note]:
    stmt = select(Note).where(Note.user_id == user_id, Note.deleted_at.is_(None))
    if list_id is not None:
        stmt = stmt.where(Note.list_id == list_id)
    if favourites_only:
        stmt = stmt.where(Note.is_favourite.is_(True))
    stmt = stmt.order_by(
        Note.is_favourite.desc(), Note.updated_at.desc(), Note.created_at.desc(), Note.id
    )
    result = await db.execute(stmt)
    notes = list(result.scalars().all())
    wanted_tags = [tag.strip().casefold() for tag in (tags or []) if tag and tag.strip()]
    if wanted_tags:
        notes = [
            note
            for note in notes
            if all(
                wanted in {tag.casefold() for tag in (note.tags or [])} for wanted in wanted_tags
            )
        ]
    clean_query = (query or "").strip()
    if clean_query:
        names = await _list_names_by_id(db, user_id)
        notes = [
            note for note in notes if _note_matches(note, names.get(note.list_id, ""), clean_query)
        ]
    await _attach_comment_counts(db, user_id, notes)
    logger.debug("Listed notes user=%s count=%d", user_id, len(notes))
    return notes


async def list_tags(db: AsyncSession, user_id: str) -> list[TagCount]:
    """Return the user's Tag vocabulary as ``{tag, count}`` entries.

    Normalization is per-Note, so different Notes may hold ``Tried`` and
    ``tried``. Both collapse into one entry, counted by Note, whose display
    spelling is the most frequent one (ties break lexicographically ascending).
    Ordered by count descending, then display Tag ascending.
    """
    result = await db.execute(
        select(Note.tags).where(Note.user_id == user_id, Note.deleted_at.is_(None))
    )
    spellings: dict[str, dict[str, int]] = {}
    for (tags,) in result.all():
        for tag in tags or []:
            counts = spellings.setdefault(tag.casefold(), {})
            counts[tag] = counts.get(tag, 0) + 1
    vocabulary: list[TagCount] = []
    for counts in spellings.values():
        display = min(counts, key=lambda spelling: (-counts[spelling], spelling))
        vocabulary.append({"tag": display, "count": sum(counts.values())})
    vocabulary.sort(key=lambda entry: (-entry["count"], entry["tag"]))
    logger.debug("Listed tags user=%s count=%d", user_id, len(vocabulary))
    return vocabulary


async def get_note(db: AsyncSession, user_id: str, note_id: str) -> Note | None:
    result = await db.execute(
        select(Note).where(Note.id == note_id, Note.user_id == user_id, Note.deleted_at.is_(None))
    )
    note = result.scalar_one_or_none()
    if note is not None:
        await _attach_comment_counts(db, user_id, [note])
    return note


async def create_note(db: AsyncSession, user_id: str, data: dict) -> Note:
    payload = dict(data)
    list_id = payload.get("list_id")
    if not list_id:
        raise ValueError("list_id is required")
    note_list = await get_note_list(db, user_id, list_id)
    if note_list is None:
        raise ValueError("list not found")
    title = (payload.get("title") or "").strip()
    if not title:
        raise ValueError("title is required")
    payload["title"] = title
    payload.setdefault("body", "")
    if "tags" in payload:
        payload["tags"] = _normalize_tags(payload["tags"])
    note = Note(user_id=user_id, **payload)
    db.add(note)
    await db.flush()
    write_effect(EffectResource.notes)
    logger.info("Note created id=%s user=%s", note.id, user_id)
    return note


async def update_note(db: AsyncSession, note: Note, data: dict) -> Note:
    payload = dict(data)
    if "title" in payload:
        title = (payload["title"] or "").strip()
        if not title:
            raise ValueError("title is required")
        payload["title"] = title
    if payload.get("list_id") is not None:
        note_list = await get_note_list(db, note.user_id, payload["list_id"])
        if note_list is None:
            raise ValueError("list not found")
    if "tags" in payload:
        payload["tags"] = _normalize_tags(payload["tags"])
    for key, value in payload.items():
        setattr(note, key, value)
    await db.flush()
    await db.refresh(note)
    await _attach_comment_counts(db, note.user_id, [note])
    write_effect(EffectResource.notes)
    logger.info("Note updated id=%s user=%s", note.id, note.user_id)
    return note


async def delete_note(db: AsyncSession, note: Note) -> None:
    """Soft-delete (#576): the note is hidden; its comments and attachments stay."""
    note.deleted_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.notes)
    logger.info("Note deleted id=%s user=%s", note.id, note.user_id)


async def restore_note(db: AsyncSession, user_id: str, note_id: str) -> Note | None:
    """Undo ``delete_note``. ``None`` when there is no such note (or its list is gone)."""
    result = await db.execute(select(Note).where(Note.id == note_id, Note.user_id == user_id))
    note = result.scalar_one_or_none()
    if note is None or await get_note_list(db, user_id, note.list_id) is None:
        return None
    note.deleted_at = None
    await db.flush()
    await db.refresh(note)
    await _attach_comment_counts(db, user_id, [note])
    write_effect(EffectResource.notes)
    logger.info("Note restored id=%s user=%s", note.id, user_id)
    return note


async def link_task(db: AsyncSession, user_id: str, list: NoteList, task_id: str) -> None:
    task = await db.get(Task, task_id)
    if task is None or task.user_id != user_id:
        raise ValueError("task not found")
    existing = await db.execute(
        select(NoteListTask).where(
            NoteListTask.list_id == list.id,
            NoteListTask.task_id == task_id,
            NoteListTask.user_id == user_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        return
    db.add(NoteListTask(user_id=user_id, list_id=list.id, task_id=task_id))
    await db.flush()
    write_effect(EffectResource.notes)
    logger.info("Note list linked list=%s task=%s user=%s", list.id, task_id, user_id)


async def unlink_task(db: AsyncSession, user_id: str, list: NoteList, task_id: str) -> None:
    result = await db.execute(
        select(NoteListTask).where(
            NoteListTask.list_id == list.id,
            NoteListTask.task_id == task_id,
            NoteListTask.user_id == user_id,
        )
    )
    link = result.scalar_one_or_none()
    if link is None:
        return
    await db.delete(link)
    await db.flush()
    write_effect(EffectResource.notes)
    logger.info("Note list unlinked list=%s task=%s user=%s", list.id, task_id, user_id)


async def list_linked_tasks(db: AsyncSession, user_id: str, list_id: str) -> list[Task]:
    result = await db.execute(
        select(Task)
        .join(NoteListTask, NoteListTask.task_id == Task.id)
        .where(
            NoteListTask.list_id == list_id,
            NoteListTask.user_id == user_id,
            Task.user_id == user_id,
        )
        .order_by(Task.title, Task.id)
    )
    return list(result.scalars().all())
