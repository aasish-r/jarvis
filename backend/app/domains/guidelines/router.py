import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.guidelines.schemas import (
    GuidelineCreate,
    GuidelineResponse,
    GuidelineUpdate,
)
from app.domains.guidelines.service import (
    archive_guideline,
    create_guideline,
    get_guideline,
    list_guidelines,
    update_guideline,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/guidelines", tags=["guidelines"])


@router.get("", response_model=list[GuidelineResponse])
async def list_guidelines_route(
    status: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await list_guidelines(db, current_user.id, status=status)
    return [GuidelineResponse.model_validate(g) for g in items]


@router.post("", response_model=GuidelineResponse)
async def create_guideline_route(
    req: GuidelineCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # model_dump() materializes the discriminated-union BaseModel inside ``params``
    # into a plain dict so the JSON column accepts it.
    guideline = await create_guideline(db, current_user.id, req.model_dump())
    return GuidelineResponse.model_validate(guideline)


@router.get("/{guideline_id}", response_model=GuidelineResponse)
async def get_guideline_route(
    guideline_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    guideline = await get_guideline(db, current_user.id, guideline_id)
    if not guideline:
        logger.info("Guideline not found id=%s user=%s", guideline_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")
    return GuidelineResponse.model_validate(guideline)


@router.patch("/{guideline_id}", response_model=GuidelineResponse)
async def update_guideline_route(
    guideline_id: str,
    req: GuidelineUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    guideline = await get_guideline(db, current_user.id, guideline_id)
    if not guideline:
        logger.info("Guideline not found id=%s user=%s", guideline_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")
    data = req.model_dump(exclude_unset=True)
    # Guard the second corruption path the schema validator can't see: a PATCH
    # that supplies only `params` (no `kind`) where params.kind disagrees with
    # the existing row's kind. The schema validator only sees fields on the
    # request, not the row in the DB, so we re-validate against the persisted
    # kind here. (See CR-02.)
    if "params" in data and "kind" not in data and data["params"]["kind"] != guideline.kind:
        raise HTTPException(
            status_code=422,
            detail="params.kind does not match existing kind; supply both to change kind",
        )
    updated = await update_guideline(db, guideline, data)
    return GuidelineResponse.model_validate(updated)


@router.delete("/{guideline_id}")
async def delete_guideline_route(
    guideline_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DELETE archives (D-09); hard delete is not exposed to the user."""
    guideline = await get_guideline(db, current_user.id, guideline_id)
    if not guideline:
        logger.info("Guideline not found id=%s user=%s", guideline_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guideline not found")
    await archive_guideline(db, guideline)
    return {"ok": True}
