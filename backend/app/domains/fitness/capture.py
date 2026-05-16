"""Fitness-page capture orchestrator: extraction + enrichment + suggestion creation."""

import logging
from datetime import date as date_type

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.enrich import enrich_meal_extractions
from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.core.models import InputSource
from app.domains.fitness.calories import preview_calories_from_parsed
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import create_suggestion

logger = logging.getLogger(__name__)


async def capture_text(
    db: AsyncSession,
    user_id: str,
    text: str,
    source_type: str,
    capture_date: date_type | None = None,
) -> dict:
    if not text.strip():
        raise ValueError("validation_error")
    capture_date = capture_date or date_type.today()
    src = InputSource(
        user_id=user_id,
        type=source_type,
        content=text,
        date=capture_date,
        extraction_status="extracting",
    )
    db.add(src)
    await db.flush()

    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    engine = ExtractionEngine(llm)
    goals = await list_goals(db, user_id)
    goals_ctx = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]
    try:
        result = await engine.run(
            text, goals=goals_ctx, today=capture_date, db=db, user_id=user_id
        )
    except Exception:
        logger.exception("Capture extraction failed source=%s user=%s", src.id, user_id)
        src.extraction_status = "failed"
        await db.flush()
        raise

    result.items = await enrich_meal_extractions(
        db,
        user_id,
        result.items,
        llm=llm,
        usda_api_key=getattr(settings, "usda_api_key", "") or "",
    )

    suggestions = []
    issues: list[str] = []
    for item in result.items:
        parsed = item.parsed_data or {}
        if item.type == "workout":
            parsed = await preview_calories_from_parsed(db, user_id, parsed)
        s = await create_suggestion(
            db,
            user_id,
            {
                "input_source_id": src.id,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": parsed,
                "goal_id": item.goal_id,
            },
        )
        suggestions.append(s)
        for issue in parsed.get("resolution_issues", []) or []:
            issues.append(issue)

    src.extraction_status = "extracted"
    await db.flush()
    return {"input_source": src, "suggestions": suggestions, "resolution_issues": issues}
