from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.learnings.schemas import (
    EvidenceCounts,
    EvidenceCreate,
    EvidenceResponse,
    EvidenceUpdate,
    EvidenceWithLearningResponse,
    LearningCreate,
    LearningDetailResponse,
    LearningResponse,
    LearningStatus,
    LearningUpdate,
)
from app.domains.learnings.service import (
    archive_learning,
    create_evidence,
    create_learning,
    delete_evidence,
    get_evidence,
    get_learning,
    get_learning_detail,
    list_evidence_in_range,
    list_learnings,
    update_evidence,
    update_learning,
)

router = APIRouter(prefix="/api/learnings", tags=["learnings"])


def _learning_response(learning, counts) -> LearningResponse:
    return LearningResponse.model_validate(learning).model_copy(
        update={"evidence_counts": EvidenceCounts(**counts)}
    )


@router.get("", response_model=list[LearningResponse])
async def list_learnings_route(
    status: LearningStatus | None = "active",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await list_learnings(db, current_user.id, status=status)
    return [_learning_response(learning, counts) for learning, counts in items]


@router.post("", response_model=LearningResponse)
async def create_learning_route(
    req: LearningCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await create_learning(db, current_user.id, req.model_dump())
    await db.commit()
    return _learning_response(learning, {"followed": 0, "drifted": 0, "noticed": 0})


@router.get("/evidence", response_model=list[EvidenceWithLearningResponse])
async def list_evidence_route(
    start: date | None = None,
    end: date | None = None,
    day: date | None = Query(default=None, alias="date"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Dated evidence for the calendar.

    Read a single day with ``?date=YYYY-MM-DD`` (a day click), or an inclusive
    ``?start=``/``?end=`` window (month activity). Spans all of the user's
    learnings, archived or not, so history predating an archive still shows.
    """
    if day is not None:
        start = end = day
    if start is None or end is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide ?date=, or both ?start= and ?end=.",
        )
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end must be on or after start.",
        )
    rows = await list_evidence_in_range(db, current_user.id, start=start, end=end)
    return [
        EvidenceWithLearningResponse(
            **EvidenceResponse.model_validate(evidence).model_dump(),
            learning_title=learning.title,
        )
        for evidence, learning in rows
    ]


@router.get("/{learning_id}", response_model=LearningDetailResponse)
async def get_learning_route(
    learning_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    detail = await get_learning_detail(db, current_user.id, learning_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    learning, counts, evidence = detail
    base = _learning_response(learning, counts)
    return LearningDetailResponse(**base.model_dump(), evidence=evidence)


@router.patch("/{learning_id}", response_model=LearningResponse)
async def update_learning_route(
    learning_id: str,
    req: LearningUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await get_learning(db, current_user.id, learning_id)
    if learning is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    updated = await update_learning(db, learning, req.model_dump(exclude_unset=True))
    await db.commit()
    detail = await get_learning_detail(db, current_user.id, updated.id)
    assert detail is not None
    _, counts, _ = detail
    return _learning_response(updated, counts)


@router.delete("/{learning_id}")
async def archive_learning_route(
    learning_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await get_learning(db, current_user.id, learning_id)
    if learning is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    await archive_learning(db, learning)
    await db.commit()
    return {"ok": True}


@router.post("/{learning_id}/evidence", response_model=EvidenceResponse)
async def create_evidence_route(
    learning_id: str,
    req: EvidenceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await get_learning(db, current_user.id, learning_id)
    if learning is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    evidence = await create_evidence(db, current_user.id, learning.id, req.model_dump())
    await db.commit()
    return EvidenceResponse.model_validate(evidence)


@router.patch("/{learning_id}/evidence/{evidence_id}", response_model=EvidenceResponse)
async def update_evidence_route(
    learning_id: str,
    evidence_id: str,
    req: EvidenceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    evidence = await get_evidence(db, current_user.id, learning_id, evidence_id)
    if evidence is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found")
    updated = await update_evidence(db, evidence, req.model_dump(exclude_unset=True))
    await db.commit()
    return EvidenceResponse.model_validate(updated)


@router.delete("/{learning_id}/evidence/{evidence_id}")
async def delete_evidence_route(
    learning_id: str,
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    evidence = await get_evidence(db, current_user.id, learning_id, evidence_id)
    if evidence is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found")
    await delete_evidence(db, evidence)
    await db.commit()
    return {"ok": True}
