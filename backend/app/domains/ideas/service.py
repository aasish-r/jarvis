"""Domain service for idea lists.

Every read and write is scoped by ``user_id``; writes declare the ``ideas``
data effect so the client can reconcile its caches. No domain logic lives in
the router or the Capabilities.
"""

import logging

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.ideas.models import Idea, IdeaList, IdeaListTask
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


def _clean_name(value: str | None) -> str:
    return (value or "").strip()


async def _get_idea_list_by_name(db: AsyncSession, user_id: str, name: str) -> IdeaList | None:
    result = await db.execute(
        select(IdeaList).where(
            IdeaList.user_id == user_id,
            func.lower(IdeaList.name) == _clean_name(name).lower(),
        )
    )
    return result.scalar_one_or_none()


async def _list_names_by_id(db: AsyncSession, user_id: str) -> dict[str, str]:
    result = await db.execute(select(IdeaList.id, IdeaList.name).where(IdeaList.user_id == user_id))
    return {row[0]: row[1] for row in result.all()}


def _idea_matches(idea: Idea, list_name: str, query: str) -> bool:
    """Case-insensitive substring match over list name, title, and note.

    The whole query is tried first; if it is not a substring, any single query
    token matching is enough.
    """
    haystacks = (list_name.lower(), idea.title.lower(), idea.note.lower())
    needle = query.lower()
    if any(needle in field for field in haystacks):
        return True
    tokens = [token for token in needle.split() if token]
    return any(token in field for token in tokens for field in haystacks)


async def list_idea_lists(db: AsyncSession, user_id: str) -> list[IdeaList]:
    result = await db.execute(
        select(IdeaList)
        .where(IdeaList.user_id == user_id)
        .order_by(func.lower(IdeaList.name), IdeaList.id)
    )
    idea_lists = list(result.scalars().all())
    logger.debug("Listed idea lists user=%s count=%d", user_id, len(idea_lists))
    return idea_lists


async def get_idea_list(db: AsyncSession, user_id: str, list_id: str) -> IdeaList | None:
    result = await db.execute(
        select(IdeaList).where(IdeaList.id == list_id, IdeaList.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def resolve_idea_list(db: AsyncSession, user_id: str, ref: str) -> IdeaList | None:
    """Resolve a list by id or by case-insensitive name, scoped to the user."""
    if not ref:
        return None
    idea_list = await get_idea_list(db, user_id, ref)
    if idea_list is not None:
        return idea_list
    return await _get_idea_list_by_name(db, user_id, ref)


async def get_or_create_idea_list(db: AsyncSession, user_id: str, name: str) -> IdeaList:
    clean = _clean_name(name)
    if not clean:
        raise ValueError("name is required")
    existing = await _get_idea_list_by_name(db, user_id, clean)
    if existing is not None:
        return existing
    return await create_idea_list(db, user_id, clean)


async def create_idea_list(
    db: AsyncSession, user_id: str, name: str, description: str = ""
) -> IdeaList:
    clean = _clean_name(name)
    if not clean:
        raise ValueError("name is required")
    if await _get_idea_list_by_name(db, user_id, clean) is not None:
        raise ValueError("A list with that name already exists")
    idea_list = IdeaList(user_id=user_id, name=clean, description=description or "")
    db.add(idea_list)
    await db.flush()
    write_effect(EffectResource.ideas)
    logger.info("Idea list created id=%s user=%s", idea_list.id, user_id)
    return idea_list


async def update_idea_list(db: AsyncSession, list: IdeaList, data: dict) -> IdeaList:
    payload = dict(data)
    if "name" in payload:
        clean = _clean_name(payload["name"])
        if not clean:
            raise ValueError("name is required")
        duplicate = await db.execute(
            select(IdeaList).where(
                IdeaList.user_id == list.user_id,
                func.lower(IdeaList.name) == clean.lower(),
                IdeaList.id != list.id,
            )
        )
        if duplicate.scalar_one_or_none() is not None:
            raise ValueError("A list with that name already exists")
        payload["name"] = clean
    for key, value in payload.items():
        setattr(list, key, value)
    await db.flush()
    await db.refresh(list)
    write_effect(EffectResource.ideas)
    logger.info("Idea list updated id=%s user=%s", list.id, list.user_id)
    return list


async def delete_idea_list(db: AsyncSession, list: IdeaList) -> None:
    await db.execute(delete(Idea).where(Idea.list_id == list.id, Idea.user_id == list.user_id))
    await db.execute(
        delete(IdeaListTask).where(
            IdeaListTask.list_id == list.id, IdeaListTask.user_id == list.user_id
        )
    )
    await db.delete(list)
    await db.flush()
    write_effect(EffectResource.ideas)
    logger.info("Idea list deleted id=%s user=%s", list.id, list.user_id)


async def list_ideas(
    db: AsyncSession,
    user_id: str,
    list_id: str | None = None,
    favourites_only: bool = False,
    query: str | None = None,
) -> list[Idea]:
    stmt = select(Idea).where(Idea.user_id == user_id)
    if list_id is not None:
        stmt = stmt.where(Idea.list_id == list_id)
    if favourites_only:
        stmt = stmt.where(Idea.is_favourite.is_(True))
    stmt = stmt.order_by(
        Idea.is_favourite.desc(), Idea.updated_at.desc(), Idea.created_at.desc(), Idea.id
    )
    result = await db.execute(stmt)
    ideas = list(result.scalars().all())
    clean_query = (query or "").strip()
    if clean_query:
        names = await _list_names_by_id(db, user_id)
        ideas = [
            idea for idea in ideas if _idea_matches(idea, names.get(idea.list_id, ""), clean_query)
        ]
    logger.debug("Listed ideas user=%s count=%d", user_id, len(ideas))
    return ideas


async def get_idea(db: AsyncSession, user_id: str, idea_id: str) -> Idea | None:
    result = await db.execute(select(Idea).where(Idea.id == idea_id, Idea.user_id == user_id))
    return result.scalar_one_or_none()


async def create_idea(db: AsyncSession, user_id: str, data: dict) -> Idea:
    payload = dict(data)
    list_id = payload.get("list_id")
    if not list_id:
        raise ValueError("list_id is required")
    idea_list = await get_idea_list(db, user_id, list_id)
    if idea_list is None:
        raise ValueError("list not found")
    title = (payload.get("title") or "").strip()
    if not title:
        raise ValueError("title is required")
    payload["title"] = title
    payload.setdefault("note", "")
    idea = Idea(user_id=user_id, **payload)
    db.add(idea)
    await db.flush()
    write_effect(EffectResource.ideas)
    logger.info("Idea created id=%s user=%s", idea.id, user_id)
    return idea


async def update_idea(db: AsyncSession, idea: Idea, data: dict) -> Idea:
    payload = dict(data)
    if "title" in payload:
        title = (payload["title"] or "").strip()
        if not title:
            raise ValueError("title is required")
        payload["title"] = title
    if payload.get("list_id") is not None:
        idea_list = await get_idea_list(db, idea.user_id, payload["list_id"])
        if idea_list is None:
            raise ValueError("list not found")
    for key, value in payload.items():
        setattr(idea, key, value)
    await db.flush()
    await db.refresh(idea)
    write_effect(EffectResource.ideas)
    logger.info("Idea updated id=%s user=%s", idea.id, idea.user_id)
    return idea


async def delete_idea(db: AsyncSession, idea: Idea) -> None:
    await db.delete(idea)
    await db.flush()
    write_effect(EffectResource.ideas)
    logger.info("Idea deleted id=%s user=%s", idea.id, idea.user_id)


async def link_task(db: AsyncSession, user_id: str, list: IdeaList, task_id: str) -> None:
    task = await db.get(Task, task_id)
    if task is None or task.user_id != user_id:
        raise ValueError("task not found")
    existing = await db.execute(
        select(IdeaListTask).where(
            IdeaListTask.list_id == list.id,
            IdeaListTask.task_id == task_id,
            IdeaListTask.user_id == user_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        return
    db.add(IdeaListTask(user_id=user_id, list_id=list.id, task_id=task_id))
    await db.flush()
    write_effect(EffectResource.ideas)
    logger.info("Idea list linked list=%s task=%s user=%s", list.id, task_id, user_id)


async def unlink_task(db: AsyncSession, user_id: str, list: IdeaList, task_id: str) -> None:
    result = await db.execute(
        select(IdeaListTask).where(
            IdeaListTask.list_id == list.id,
            IdeaListTask.task_id == task_id,
            IdeaListTask.user_id == user_id,
        )
    )
    link = result.scalar_one_or_none()
    if link is None:
        return
    await db.delete(link)
    await db.flush()
    write_effect(EffectResource.ideas)
    logger.info("Idea list unlinked list=%s task=%s user=%s", list.id, task_id, user_id)


async def list_linked_tasks(db: AsyncSession, user_id: str, list_id: str) -> list[Task]:
    result = await db.execute(
        select(Task)
        .join(IdeaListTask, IdeaListTask.task_id == Task.id)
        .where(
            IdeaListTask.list_id == list_id,
            IdeaListTask.user_id == user_id,
            Task.user_id == user_id,
        )
        .order_by(Task.title, Task.id)
    )
    return list(result.scalars().all())
