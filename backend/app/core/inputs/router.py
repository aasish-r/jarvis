import logging
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.inputs.schemas import InputCreate, InputResponse
from app.core.inputs.service import create_input_source, get_input_source, list_input_sources
from app.core.models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/inputs", tags=["inputs"])


@router.get("", response_model=list[InputResponse])
async def list_inputs_route(
    type: str | None = Query(default=None),
    date: Date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    inputs = await list_input_sources(db, current_user.id, type, date)
    return [InputResponse.model_validate(inp) for inp in inputs]


@router.post("", response_model=InputResponse)
async def create_input_route(
    req: InputCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    input_source = await create_input_source(
        db, current_user.id, req.model_dump(exclude_unset=True)
    )
    return InputResponse.model_validate(input_source)


@router.get("/{input_id}", response_model=InputResponse)
async def get_input_route(
    input_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    input_source = await get_input_source(db, current_user.id, input_id)
    if not input_source:
        logger.info("Input not found id=%s user=%s", input_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Input not found")
    return InputResponse.model_validate(input_source)
