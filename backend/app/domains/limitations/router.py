import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.limitations.schemas import LimitationOut
from app.domains.limitations.service import close_limitation, list_limitations

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/limitations", tags=["limitations"])


@router.get("", response_model=list[LimitationOut])
async def list_limitations_route(
    status_filter: str = Query(default="open", alias="status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    limitations = await list_limitations(db, current_user.id, status_filter)
    return [LimitationOut.model_validate(limitation) for limitation in limitations]


@router.post("/{limitation_id}/close", response_model=LimitationOut)
async def close_limitation_route(
    limitation_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        limitation = await close_limitation(db, current_user.id, limitation_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    await db.commit()
    return LimitationOut.model_validate(limitation)
