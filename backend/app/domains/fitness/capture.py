"""Fitness-page capture orchestrator: extraction + enrichment + suggestion creation."""

import logging
from datetime import date as date_type

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.enrich import enrich_meal_extractions
from app.ai.extraction import ExtractionEngine
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.core.time import today as user_today
from app.domains.fitness.calories import preview_calories_from_parsed
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import materialize_or_stage_extracted_item

logger = logging.getLogger(__name__)


async def capture_text(
    db: AsyncSession,
    user_id: str,
    text: str,
    source_type: str,
    capture_date: date_type | None = None,
    llm: LLMClient | None = None,
) -> dict:
    if not text.strip():
        raise ValueError("validation_error")
    capture_date = capture_date or await user_today(db, user_id)
    src = InputSource(
        user_id=user_id,
        type=source_type,
        content=text,
        date=capture_date,
        extraction_status="extracting",
    )
    db.add(src)
    await db.flush()

    llm = llm or get_llm_client(model=settings.extraction_model)
    engine = ExtractionEngine(llm)
    goals = await list_goals(db, user_id)
    goals_ctx = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]
    try:
        result = await engine.run(text, goals=goals_ctx, today=capture_date, db=db, user_id=user_id)
    except Exception:
        logger.exception("Capture extraction failed source=%s user=%s", src.id, user_id)
        src.extraction_status = "failed"
        # Commit before re-raising: get_db() rolls the request session back on
        # any exception, which would silently discard the user's text and leave
        # nothing to retry. Mirrors the journal path (which keeps the failed
        # entry) and the fitness-errors contract "source still created". Prod
        # 2026-09-11: a DeepSeek 402 (Insufficient Balance) 500'd every capture
        # and the user had to retype their meal from scratch.
        await db.commit()
        raise

    result.items = await enrich_meal_extractions(
        db,
        user_id,
        result.items,
        llm=llm,
        usda_api_key=getattr(settings, "usda_api_key", "") or "",
    )

    suggestions = []
    saved = []
    issues: list[str] = []
    for item in result.items:
        parsed = item.parsed_data or {}
        if item.type == "workout":
            parsed = await preview_calories_from_parsed(db, user_id, parsed)
            item = item.model_copy(update={"parsed_data": parsed})
        outcome = await materialize_or_stage_extracted_item(db, user_id, item, src.id)
        if outcome.suggestion:
            suggestions.append(outcome.suggestion)
        if outcome.saved:
            saved.append(outcome.record_summary)
        for issue in parsed.get("resolution_issues", []) or []:
            issues.append(issue)

    src.extraction_status = "extracted"
    await db.flush()
    write_effect(EffectResource.fitness)
    write_effect(EffectResource.suggestions)
    return {
        "input_source": src,
        "suggestions": suggestions,
        "saved": saved,
        "resolution_issues": issues,
    }
