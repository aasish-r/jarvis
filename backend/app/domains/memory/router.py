"""HTTP surface for the memory domain, mounted at ``/api/memories``.

Every row is owner-scoped and carries the derived, tz-aware ``next_occurrence``
for schedule-bearing facts. Writes emit the ``memory`` Effect; the router
commits.
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import now as user_now
from app.domains.memory import service
from app.domains.memory.schemas import (
    MemoryClearResponse,
    MemoryCreate,
    MemoryListResponse,
    MemoryResponse,
    MemoryUpdate,
    PrivateFactInfo,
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
    memory = await service.remember(db, current_user.id, req.model_dump(exclude_unset=True))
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
    restored = await service.restore_memory(db, memory)
    await db.commit()
    local_now, tz = await _local_clock(db, current_user.id)
    return _memory_response(restored, local_now, tz)
