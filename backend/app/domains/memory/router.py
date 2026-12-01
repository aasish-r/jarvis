"""HTTP surface for the memory domain, mounted at ``/api/memories``.

Every row is owner-scoped and carries the derived, tz-aware ``next_occurrence``
for schedule-bearing facts. Writes emit the ``memory`` Effect; the router
commits.

A private fact (#543) is listed with ``private: {field, scope, scope_label, set}``
and never its value; ``PUT /private`` replaces (or sets) one. That route reads its
own body so a validation error never echoes the submitted value.
``POST /{id}/reveal`` (#547) returns one fact's value for the owner's tap on Show,
with ``Cache-Control: no-store``; any other row answers the missing-memory 404.
"""

import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import now as user_now
from app.domains.memory import private, service
from app.domains.memory.schemas import (
    MemoryClearResponse,
    MemoryCreate,
    MemoryListResponse,
    MemoryResponse,
    MemoryUpdate,
    PrivateFactInfo,
    PrivateFactPut,
    PrivateFactReveal,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/memories", tags=["memories"])

_LIST_STATUSES = Literal["active", "forgotten", "all"]


def _memory_response(memory, now, tz) -> MemoryResponse:
    response = MemoryResponse.model_validate(memory)
    if memory.category == "private" and memory.private_field:
        # Which fact and its label, never the value (#543).
        response.private = PrivateFactInfo(
            field=memory.private_field, scope=memory.private_scope, scope_label=memory.text
        )
    if memory.status == "active":
        response.next_occurrence = service.next_occurrence(memory.schedule, now, tz)
    return response


async def _local_clock(db: AsyncSession, user_id: str):
    local_now = await user_now(db, user_id)
    return local_now, local_now.tzinfo


@router.get("", response_model=MemoryListResponse)
async def list_memories_route(
    status: _LIST_STATUSES = "active",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    memories = await service.list_memories(db, current_user.id, status=status)
    local_now, tz = await _local_clock(db, current_user.id)
    return MemoryListResponse(
        memories=[_memory_response(memory, local_now, tz) for memory in memories],
        total=len(memories),
        enabled=await service.get_memory_enabled_for_user(db, current_user.id),
    )


@router.post("", response_model=MemoryResponse)
async def remember_route(
    req: MemoryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        memory = await service.remember(db, current_user.id, req.model_dump(exclude_unset=True))
    except service.EverywhereFull as exc:
        # Everywhere holds at most 8; the owner moves one out first (ADR-0060).
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await db.commit()
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(memory, local_now, tz)


@router.delete("", response_model=MemoryClearResponse)
async def clear_memories_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    forgotten = await service.clear_memories(db, current_user.id)
    await db.commit()
    return MemoryClearResponse(forgotten=forgotten)


def _private_put_errors(exc: ValidationError) -> list[dict]:
    """Validation details without the submitted input (it may be the value)."""
    return [
        {"loc": ["body", *error["loc"]], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors(include_input=False, include_url=False, include_context=False)
    ]


@router.put(
    "/private",
    response_model=MemoryResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": PrivateFactPut.model_json_schema()}},
        }
    },
)
async def put_private_fact_route(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Replace (or set) one private fact; the response names it and never its value.

    Replacing forgets the previous row, so restoring that row is the Undo.
    """
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Body must be JSON."
        ) from None
    try:
        req = PrivateFactPut.model_validate(body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=_private_put_errors(exc)
        ) from None
    try:
        written = await private.set_private(db, current_user.id, req.field, req.scope, req.value)
    except private.InvalidPrivateFact as refusal:
        # Names the field, never the value.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(refusal)) from None
    await db.commit()
    logger.info(
        "Private fact set user=%s field=%s replaced=%s",
        current_user.id,
        req.field,
        written.replaced_id is not None,
    )
    memory = await service.get_memory(db, current_user.id, written.memory_id)
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(memory, local_now, tz)


@router.post("/{memory_id}/reveal", response_model=PrivateFactReveal)
async def reveal_private_fact_route(
    memory_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """One private fact's value, for the owner's own tap on Show (#547, ADR-0058).

    Only the owner's own active private row answers; every other id (another owner's,
    forgotten, not private, unknown, or a value that no longer decrypts) gets the same
    404 as a missing memory. The response is never cached and the value never logged.
    """
    revealed = await private.reveal_private(db, current_user.id, memory_id)
    if revealed is None:
        logger.info("Memory not found id=%s user=%s", memory_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    field, value = revealed
    logger.info("Private fact revealed user=%s id=%s field=%s", current_user.id, memory_id, field)
    response.headers["Cache-Control"] = "no-store"
    return PrivateFactReveal(value=value)


@router.get("/{memory_id}", response_model=MemoryResponse)
async def get_memory_route(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    memory = await service.get_memory(db, current_user.id, memory_id)
    if memory is None:
        logger.info("Memory not found id=%s user=%s", memory_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(memory, local_now, tz)


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory_route(
    memory_id: str,
    req: MemoryUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    memory = await service.get_memory(db, current_user.id, memory_id)
    if memory is None:
        logger.info("Memory not found id=%s user=%s", memory_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    try:
        updated = await service.update_memory(db, memory, req.model_dump(exclude_unset=True))
    except ValueError as exc:
        # A private fact is replaced through PUT /private, never edited (#543).
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await db.commit()
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(updated, local_now, tz)


@router.delete("/{memory_id}", response_model=MemoryResponse)
async def forget_memory_route(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft delete: the fact disappears from lists and the digest; restore undoes it."""
    memory = await service.get_memory(db, current_user.id, memory_id)
    if memory is None:
        logger.info("Memory not found id=%s user=%s", memory_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    forgotten = await service.forget_memory(db, memory)
    await db.commit()
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(forgotten, local_now, tz)


@router.post("/{memory_id}/restore", response_model=MemoryResponse)
async def restore_memory_route(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    memory = await service.get_memory(db, current_user.id, memory_id)
    if memory is None:
        logger.info("Memory not found id=%s user=%s", memory_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    try:
        restored = await service.restore_memory(db, memory)
    except service.EverywhereFull as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await db.commit()
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(restored, local_now, tz)
