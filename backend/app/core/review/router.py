from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.review.service import bulk_action, list_pending

router = APIRouter(prefix="/api/review", tags=["review"])


class BulkAction(BaseModel):
    table: str
    id: str
    action: str
    edits: dict | None = None


class BulkRequest(BaseModel):
    actions: list[BulkAction]


@router.get("/pending")
async def get_pending_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await list_pending(db, current_user.id)


@router.patch("/bulk")
async def bulk_action_route(
    req: BulkRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    actions_dicts = [action.model_dump() for action in req.actions]
    processed = await bulk_action(db, current_user.id, actions_dicts)
    return {"ok": True, "processed": processed}
