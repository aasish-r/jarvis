import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.ideas.models import IdeaList
from app.domains.ideas.schemas import (
    IdeaCreate,
    IdeaListCreate,
    IdeaListResponse,
    IdeaListTaskLink,
    IdeaListUpdate,
    IdeaResponse,
    IdeaUpdate,
    serialize_idea,
    serialize_idea_list,
)
from app.domains.ideas.service import (
    create_idea,
    create_idea_list,
    delete_idea,
    delete_idea_list,
    get_idea,
    get_idea_list,
    link_task,
    list_idea_lists,
    list_ideas,
    list_linked_tasks,
    unlink_task,
    update_idea,
    update_idea_list,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ideas", tags=["ideas"])


async def _list_response(db: AsyncSession, user_id: str, idea_list: IdeaList) -> IdeaListResponse:
    ideas = await list_ideas(db, user_id, list_id=idea_list.id)
    linked = await list_linked_tasks(db, user_id, idea_list.id)
    return serialize_idea_list(idea_list, len(ideas), linked)


async def _idea_response(db: AsyncSession, user_id: str, idea) -> IdeaResponse:
    idea_list = await get_idea_list(db, user_id, idea.list_id)
    list_name = idea_list.name if idea_list is not None else ""
    return serialize_idea(idea, list_name)


@router.get("/lists", response_model=list[IdeaListResponse])
async def list_idea_lists_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea_lists = await list_idea_lists(db, current_user.id)
    return [await _list_response(db, current_user.id, idea_list) for idea_list in idea_lists]


@router.post("/lists", response_model=IdeaListResponse)
async def create_idea_list_route(
    req: IdeaListCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        idea_list = await create_idea_list(db, current_user.id, req.name, req.description)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _list_response(db, current_user.id, idea_list)


@router.patch("/lists/{list_id}", response_model=IdeaListResponse)
async def update_idea_list_route(
    list_id: str,
    req: IdeaListUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea_list = await get_idea_list(db, current_user.id, list_id)
    if idea_list is None:
        logger.info("Idea list not found id=%s user=%s", list_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        updated = await update_idea_list(db, idea_list, req.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _list_response(db, current_user.id, updated)


@router.delete("/lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_idea_list_route(
    list_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea_list = await get_idea_list(db, current_user.id, list_id)
    if idea_list is None:
        logger.info("Idea list not found id=%s user=%s", list_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    await delete_idea_list(db, idea_list)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/lists/{list_id}/tasks", status_code=status.HTTP_204_NO_CONTENT)
async def link_idea_list_task_route(
    list_id: str,
    req: IdeaListTaskLink,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea_list = await get_idea_list(db, current_user.id, list_id)
    if idea_list is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        await link_task(db, current_user.id, idea_list, req.task_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/lists/{list_id}/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_idea_list_task_route(
    list_id: str,
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea_list = await get_idea_list(db, current_user.id, list_id)
    if idea_list is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    await unlink_task(db, current_user.id, idea_list, task_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("", response_model=list[IdeaResponse])
async def list_ideas_route(
    list_id: str | None = Query(default=None),
    favourites_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if list_id is not None:
        idea_list = await get_idea_list(db, current_user.id, list_id)
        if idea_list is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
        ideas = await list_ideas(
            db, current_user.id, list_id=list_id, favourites_only=favourites_only, query=q
        )
        return [serialize_idea(idea, idea_list.name) for idea in ideas]

    ideas = await list_ideas(db, current_user.id, favourites_only=favourites_only, query=q)
    names = {
        idea_list.id: idea_list.name for idea_list in await list_idea_lists(db, current_user.id)
    }
    return [serialize_idea(idea, names.get(idea.list_id, "")) for idea in ideas]


@router.post("", response_model=IdeaResponse)
async def create_idea_route(
    req: IdeaCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea_list = await get_idea_list(db, current_user.id, req.list_id)
    if idea_list is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        idea = await create_idea(db, current_user.id, req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return serialize_idea(idea, idea_list.name)


@router.patch("/{idea_id}", response_model=IdeaResponse)
async def update_idea_route(
    idea_id: str,
    req: IdeaUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea = await get_idea(db, current_user.id, idea_id)
    if idea is None:
        logger.info("Idea not found id=%s user=%s", idea_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Idea not found")
    data = req.model_dump(exclude_unset=True)
    if data.get("list_id") is not None:
        idea_list = await get_idea_list(db, current_user.id, data["list_id"])
        if idea_list is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        updated = await update_idea(db, idea, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _idea_response(db, current_user.id, updated)


@router.delete("/{idea_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_idea_route(
    idea_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    idea = await get_idea(db, current_user.id, idea_id)
    if idea is None:
        logger.info("Idea not found id=%s user=%s", idea_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Idea not found")
    await delete_idea(db, idea)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
