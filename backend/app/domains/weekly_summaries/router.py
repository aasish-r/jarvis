import logging
from datetime import date as Date
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.goal_decomposer import GoalDecomposer
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.goals.progress_service import list_progress
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import create_suggestion, generate_goal_nudges
from app.domains.tasks.service import list_tasks
from app.domains.weekly_summaries.schemas import (
    GenerateRequest,
    WeeklySummaryPreview,
    WeeklySummaryResponse,
)
from app.domains.weekly_summaries.service import generate, get_by_week, get_latest, list_history

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/weekly-summary", tags=["weekly-summary"])


@router.get("/history", response_model=list[WeeklySummaryPreview])
async def list_history_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summaries = await list_history(db, current_user.id)
    return [
        WeeklySummaryPreview(
            week_start=summary.week_start,
            week_end=summary.week_start + timedelta(days=6),
            narrative_preview=summary.narrative[:160],
            generated_at=summary.generated_at,
        )
        for summary in summaries
    ]


@router.get("/latest", response_model=WeeklySummaryResponse)
async def get_latest_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await get_latest(db, current_user.id)
    if not summary:
        logger.info("Weekly summary not found user=%s", current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No summaries found")
    return WeeklySummaryResponse.model_validate(summary)


@router.get("", response_model=WeeklySummaryResponse)
async def get_by_week_route(
    week: Date = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await get_by_week(db, current_user.id, week)
    if not summary:
        logger.info("Weekly summary not found week=%s user=%s", week, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found")
    return WeeklySummaryResponse.model_validate(summary)


@router.post("/generate", response_model=WeeklySummaryResponse)
async def generate_route(
    req: GenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await generate(db, current_user.id, req.week_start)

    # Piggyback: goal → task decomposition
    try:
        goals = await list_goals(db, current_user.id)
        active_goals = [g for g in goals if g.status == "active"]
        if active_goals:
            llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
            decomposer = GoalDecomposer(llm)

            all_tasks = await list_tasks(db, current_user.id)
            existing = [
                {"title": t.title, "goal_id": t.goal_id}
                for t in all_tasks
                if t.status not in ("done", "skipped")
            ]
            goals_context = [
                {"id": g.id, "name": g.name, "description": g.description, "why": g.why}
                for g in active_goals
            ]

            recent_progress = []
            for g in active_goals:
                progress = await list_progress(db, current_user.id, g.id)
                cutoff = req.week_start - timedelta(days=14)
                recent = [
                    {"goal_id": g.id, "note": p.note, "sentiment": p.sentiment, "date": str(p.date)}
                    for p in progress
                    if p.date >= cutoff
                ]
                recent_progress.extend(recent)

            result = await decomposer.decompose(goals_context, existing, recent_progress)
            for item in result.items:
                await create_suggestion(
                    db,
                    current_user.id,
                    {
                        "type": item.type,
                        "body_text": item.body_text,
                        "parsed_data": item.parsed_data,
                        "goal_id": item.goal_id,
                        "status": "pending",
                    },
                )
            logger.info(
                "Goal decomposition created %d suggestions user=%s",
                len(result.items),
                current_user.id,
            )
    except Exception:
        logger.exception("Goal decomposition failed user=%s", current_user.id)

    # Piggyback: goal nudge generation
    try:
        await generate_goal_nudges(db, current_user.id)
    except Exception:
        logger.exception("Goal nudge generation failed user=%s", current_user.id)

    return WeeklySummaryResponse.model_validate(summary)
