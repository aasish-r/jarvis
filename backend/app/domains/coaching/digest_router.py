"""HTTP surface for the daily digest (#186).

Two routes, both owner-scoped: read the day's digest (assembling it if this is
the first request for the day) and answer one item. The router is a thin
transport over ``coaching.digest`` — it never selects signals or words copy. It
is intentionally separate from ``daily_reflections.router`` because the digest
is answerable and the summary is immutable.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.coaching_digest import accept_prompt_line
from app.core.auth.dependencies import get_user_from_jwt_or_device
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as user_today
from app.domains.coaching.digest import (
    DIGEST_CAP,
    DigestItemNotFoundError,
    answer_digest_item,
    coach_digest,
    journal_prompts,
    pending_digest,
    prompt_question,
)

router = APIRouter(prefix="/api/coaching/digest", tags=["coaching"])


class DigestItemResponse(BaseModel):
    id: str
    kind: str
    statement: str
    question: str
    status: str
    carried_from: date | None
    answer_reason: str | None

    model_config = ConfigDict(from_attributes=True)


class DigestResponse(BaseModel):
    date: date
    items: list[DigestItemResponse]
    cap: int = DIGEST_CAP


class JournalPromptResponse(BaseModel):
    """Mirrors ``journal.schemas.JournalPromptResponse`` (coaching may not import journal)."""

    id: str
    source: Literal["coach", "journal"]
    kind: str
    question: str


class JournalPromptsResponse(BaseModel):
    date: date
    prompts: list[JournalPromptResponse]


class JournalPromptAcceptResponse(BaseModel):
    prompt_id: str
    line: str


class DigestAnswerRequest(BaseModel):
    status: str
    # Optional for both outcomes; when given it must be one of the eight.
    reason: str | None = None


@router.get("", response_model=DigestResponse)
async def get_digest(
    date_: date | None = Query(None, alias="date"),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    day = date_ or await user_today(db, current_user.id)
    items = coach_digest(await pending_digest(db, current_user.id, today=day))
    return DigestResponse(
        date=day,
        items=[DigestItemResponse.model_validate(item) for item in items],
        cap=DIGEST_CAP,
    )


@router.get("/prompts", response_model=JournalPromptsResponse)
async def get_prompts(
    date_: date | None = Query(None, alias="date"),
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    """The journal page's open prompts (#549): no status, no carried-over date."""
    day = date_ or await user_today(db, current_user.id)
    items = await journal_prompts(db, current_user.id, today=day)
    return JournalPromptsResponse(
        date=day,
        prompts=[
            JournalPromptResponse(
                id=item.id,
                source=item.source,
                kind=item.kind,
                question=prompt_question(item),
            )
            for item in items
        ],
    )


@router.post("/{item_id}/accept", response_model=JournalPromptAcceptResponse)
async def accept_item(
    item_id: str,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    try:
        line = await accept_prompt_line(db, current_user.id, item_id)
    except DigestItemNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return JournalPromptAcceptResponse(prompt_id=item_id, line=line)


@router.post("/{item_id}/answer", response_model=DigestItemResponse)
async def answer_item(
    item_id: str,
    body: DigestAnswerRequest,
    current_user: User = Depends(get_user_from_jwt_or_device),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await answer_digest_item(
            db,
            current_user.id,
            item_id,
            status=body.status,
            reason=body.reason,
        )
    except DigestItemNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Digest item not found"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return DigestItemResponse.model_validate(item)


__all__ = [
    "DigestAnswerRequest",
    "DigestItemResponse",
    "DigestResponse",
    "router",
]
