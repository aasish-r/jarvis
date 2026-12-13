import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.notes.models import NoteList
from app.domains.notes.schemas import (
    NoteCreate,
    NoteListCreate,
    NoteListResponse,
    NoteListTaskLink,
    NoteListUpdate,
    NoteResponse,
    NoteUpdate,
    TagSummary,
    serialize_note,
    serialize_note_list,
)
from app.domains.notes.service import (
    create_note,
    create_note_list,
    delete_note,
    delete_note_list,
    get_note,
    get_note_list,
    link_task,
    list_linked_tasks,
    list_note_lists,
    list_notes,
    list_tags,
    restore_note,
    unlink_task,
    update_note,
    update_note_list,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/notes", tags=["notes"])


async def _list_response(db: AsyncSession, user_id: str, note_list: NoteList) -> NoteListResponse:
    notes = await list_notes(db, user_id, list_id=note_list.id)
    linked = await list_linked_tasks(db, user_id, note_list.id)
    return serialize_note_list(note_list, len(notes), linked)


async def _note_response(db: AsyncSession, user_id: str, note) -> NoteResponse:
    note_list = await get_note_list(db, user_id, note.list_id)
    list_name = note_list.name if note_list is not None else ""
    return serialize_note(note, list_name, note.comment_count)


@router.get("/lists", response_model=list[NoteListResponse])
async def list_note_lists_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note_lists = await list_note_lists(db, current_user.id)
    return [await _list_response(db, current_user.id, note_list) for note_list in note_lists]


@router.post("/lists", response_model=NoteListResponse)
async def create_note_list_route(
    req: NoteListCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        note_list = await create_note_list(db, current_user.id, req.name, req.description)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _list_response(db, current_user.id, note_list)


@router.patch("/lists/{list_id}", response_model=NoteListResponse)
async def update_note_list_route(
    list_id: str,
    req: NoteListUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note_list = await get_note_list(db, current_user.id, list_id)
    if note_list is None:
        logger.info("Note list not found id=%s user=%s", list_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        updated = await update_note_list(db, note_list, req.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _list_response(db, current_user.id, updated)


@router.delete("/lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note_list_route(
    list_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note_list = await get_note_list(db, current_user.id, list_id)
    if note_list is None:
        logger.info("Note list not found id=%s user=%s", list_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    await delete_note_list(db, note_list)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/lists/{list_id}/tasks", status_code=status.HTTP_204_NO_CONTENT)
async def link_note_list_task_route(
    list_id: str,
    req: NoteListTaskLink,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note_list = await get_note_list(db, current_user.id, list_id)
    if note_list is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        await link_task(db, current_user.id, note_list, req.task_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/lists/{list_id}/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_note_list_task_route(
    list_id: str,
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note_list = await get_note_list(db, current_user.id, list_id)
    if note_list is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    await unlink_task(db, current_user.id, note_list, task_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tags", response_model=list[TagSummary])
async def list_tags_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await list_tags(db, current_user.id)


@router.get("", response_model=list[NoteResponse])
async def list_notes_route(
    list_id: str | None = Query(default=None),
    favourites_only: bool = Query(default=False),
    q: str | None = Query(default=None),
    tag: list[str] | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if list_id is not None:
        note_list = await get_note_list(db, current_user.id, list_id)
        if note_list is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
        notes = await list_notes(
            db,
            current_user.id,
            list_id=list_id,
            favourites_only=favourites_only,
            query=q,
            tags=tag,
        )
        return [serialize_note(note, note_list.name, note.comment_count) for note in notes]

    notes = await list_notes(
        db, current_user.id, favourites_only=favourites_only, query=q, tags=tag
    )
    names = {
        note_list.id: note_list.name for note_list in await list_note_lists(db, current_user.id)
    }
    return [serialize_note(note, names.get(note.list_id, ""), note.comment_count) for note in notes]


@router.post("", response_model=NoteResponse)
async def create_note_route(
    req: NoteCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note_list = await get_note_list(db, current_user.id, req.list_id)
    if note_list is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        note = await create_note(db, current_user.id, req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return serialize_note(note, note_list.name)


@router.patch("/{note_id}", response_model=NoteResponse)
async def update_note_route(
    note_id: str,
    req: NoteUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note = await get_note(db, current_user.id, note_id)
    if note is None:
        logger.info("Note not found id=%s user=%s", note_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    data = req.model_dump(exclude_unset=True)
    if data.get("list_id") is not None:
        note_list = await get_note_list(db, current_user.id, data["list_id"])
        if note_list is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")
    try:
        updated = await update_note(db, note, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return await _note_response(db, current_user.id, updated)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note_route(
    note_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note = await get_note(db, current_user.id, note_id)
    if note is None:
        logger.info("Note not found id=%s user=%s", note_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    await delete_note(db, note)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{note_id}/restore", response_model=NoteResponse)
async def restore_note_route(
    note_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Undo a note delete: the note returns with its comments and attachments."""
    note = await restore_note(db, current_user.id, note_id)
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")
    await db.commit()
    return await _note_response(db, current_user.id, note)
