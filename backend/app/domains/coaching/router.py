"""HTTP surface for the coaching day loop, mounted at ``/api/coaching`` (#199).

One read: the day line the shell shows above the plan. It is coaching-owned
because the line composes coaching facts (dispositions, commitments) with the
timetable's arithmetic, and the edge must run ``surfaces -> coaching`` rather
than ``planner -> coaching`` (design record §12 I1). No write lives here — the
day loop's writes are Capabilities (``coaching.disposition``), so they run
through the same trust and effect machinery as every other Assistant action.

The digest route is a separate lane; this router owns only ``/day-line``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.coaching.day_line import day_line

router = APIRouter(prefix="/api/coaching", tags=["coaching"])


class DayLineResponse(BaseModel):
    line: str | None


@router.get("/day-line", response_model=DayLineResponse)
async def get_day_line_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DayLineResponse:
    """Today's quiet line, or ``null`` when there is nothing true to say."""
    line = await day_line(db, current_user.id)
    return DayLineResponse(line=line.text if line is not None else None)


__all__ = ["DayLineResponse", "router"]
