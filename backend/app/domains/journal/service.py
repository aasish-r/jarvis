import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.core.models import InputSource
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import create_suggestion, dismiss_by_input_source

logger = logging.getLogger(__name__)


async def upsert_entry(db: AsyncSession, user_id: str, entry_date: date, text: str) -> InputSource:
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == entry_date,
        )
    )
    entry = result.scalar_one_or_none()
    if entry is None:
        entry = InputSource(user_id=user_id, type="journal", content=text, date=entry_date)
        db.add(entry)
    else:
        entry.content = text
    await db.flush()
    logger.info("Journal entry upserted date=%s user=%s id=%s", entry_date, user_id, entry.id)
    await db.refresh(entry)
    return entry


async def get_entry(db: AsyncSession, user_id: str, entry_date: date) -> InputSource | None:
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == entry_date,
        )
    )
    return result.scalar_one_or_none()


async def list_recent(db: AsyncSession, user_id: str, days: int = 7) -> list[InputSource]:
    logger.debug("Listed recent entries user=%s days=%d", user_id, days)
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
        )
        .order_by(InputSource.date.desc())
        .limit(days)
    )
    return list(result.scalars().all())


async def list_entry_dates(
    db: AsyncSession, user_id: str, from_date: date, to_date: date
) -> list[date]:
    result = await db.execute(
        select(InputSource.date)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= from_date,
            InputSource.date <= to_date,
        )
        .order_by(InputSource.date.asc())
    )
    return list(result.scalars().all())


async def trigger_extraction(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    logger.info("Extraction triggered entry=%s user=%s", entry.id, user_id)
    entry.extraction_status = "extracting"
    await db.flush()

    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    engine = ExtractionEngine(llm)

    goals = await list_goals(db, user_id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]

    try:
        result = await engine.run(entry.content, goals=goals_context, today=entry.date)
        await log_llm_call(
            db,
            user_id,
            "extract",
            entry.content[:500],
            {"item_count": len(result.items)},
            settings.extraction_model,
            source_id=entry.id,
        )
    except Exception:
        logger.error("Extraction failed entry=%s user=%s", entry.id, user_id)
        entry.extraction_status = "failed"
        await db.flush()
        raise

    # Dismiss old pending suggestions from same input_source
    await dismiss_by_input_source(db, user_id, entry.id)

    # Create new suggestions
    for item in result.items:
        await create_suggestion(
            db,
            user_id,
            {
                "input_source_id": entry.id,
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
                "goal_id": item.goal_id,
            },
        )

    entry.extraction_status = "extracted"
    await db.flush()
    logger.info(
        "Extraction complete entry=%s items=%d user=%s", entry.id, len(result.items), user_id
    )

    # Trigger weekly summary on Saturday
    if entry.date.weekday() == 5:  # Saturday
        week_start = entry.date - timedelta(days=entry.date.weekday())
        try:
            from app.domains.weekly_summaries.service import generate as generate_weekly_summary

            await generate_weekly_summary(db, user_id, week_start)
        except Exception:
            logger.warning(
                "Weekly summary generation failed for week=%s user=%s", week_start, user_id
            )

    return len(result.items)
