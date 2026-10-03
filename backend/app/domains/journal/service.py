import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.extraction import ExtractionEngine
from app.ai.llm import get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import (
    dismiss_by_input_source,
    materialize_or_stage_extracted_item,
)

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
        if entry.content != text and entry.extraction_status == "extracted":
            entry.extraction_status = "stale"
        entry.content = text
    await db.flush()
    write_effect(EffectResource.journal)
    logger.info("Journal entry upserted date=%s user=%s id=%s", entry_date, user_id, entry.id)
    await db.refresh(entry)
    return entry


async def append_entry(db: AsyncSession, user_id: str, entry_date: date, text: str) -> InputSource:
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
        if entry.extraction_status == "extracted":
            entry.extraction_status = "stale"
        entry.content = f"{entry.content}\n\n---\n{text}"
    await db.flush()
    write_effect(EffectResource.journal)
    logger.info("Journal entry appended date=%s user=%s id=%s", entry_date, user_id, entry.id)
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


async def _clear_direct_records_for_journal_source(
    db: AsyncSession, user_id: str, input_source_id: str
) -> None:
    """Replace records derived from this journal source on re-extraction."""
    from app.domains.events.models import GenericEvent
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.fitness.weight_models import WeightLog
    from app.domains.goals.models import GoalProgress
    from app.domains.health.models import HealthOccurrence
    from app.domains.learnings.models import LearningEvidence
    from app.domains.mental.models import MentalFitnessLog
    from app.domains.nutrition.models import NutritionLog
    from app.domains.sleep.models import SleepLog
    from app.domains.tasks.models import Task

    source_links = (
        (Task, Task.source_id),
        (PhysicalFitnessLog, PhysicalFitnessLog.source_id),
        (WeightLog, WeightLog.source_id),
        (NutritionLog, NutritionLog.source_id),
        (SleepLog, SleepLog.source_id),
        (MentalFitnessLog, MentalFitnessLog.source_id),
        (GenericEvent, GenericEvent.source_id),
        (GoalProgress, GoalProgress.source_id),
        (LearningEvidence, LearningEvidence.input_source_id),
        (HealthOccurrence, HealthOccurrence.source_journal_id),
    )
    for model, source_column in source_links:
        records = (
            await db.scalars(
                select(model).where(
                    model.user_id == user_id,
                    source_column == input_source_id,
                )
            )
        ).all()
        for record in records:
            await db.delete(record)
    await db.flush()


async def trigger_extraction(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    logger.info("Extraction triggered entry=%s user=%s", entry.id, user_id)
    entry.extraction_status = "extracting"
    await db.flush()

    llm = get_llm_client(settings.extraction_model)
    engine = ExtractionEngine(llm)

    goals = await list_goals(db, user_id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]

    try:
        result = await engine.run(
            entry.content,
            goals=goals_context,
            today=entry.date,
            db=db,
            user_id=user_id,
        )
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

    from app.ai.enrich import enrich_meal_extractions

    result.items = await enrich_meal_extractions(
        db, user_id, result.items, llm=llm, usda_api_key=settings.usda_api_key
    )

    await _clear_direct_records_for_journal_source(db, user_id, entry.id)

    # Dedup against existing suggestions for this entry
    from app.ai.schemas import JudgeDecision
    from app.ai.suggestion_judge import SuggestionJudge
    from app.domains.suggestions.service import list_by_input_source, update_suggestion

    existing = await list_by_input_source(db, user_id, entry.id)

    if result.items and existing:
        judge_llm = get_llm_client(settings.simple_model)
        judge = SuggestionJudge(judge_llm)
        try:
            decisions = await judge.judge(existing, result.items)
            logger.info("Judge returned %d decisions", len(decisions))
        except Exception:
            logger.warning(
                "Judge failed entry=%s user=%s; falling back to dismiss-and-recreate",
                entry.id,
                user_id,
                exc_info=True,
            )
            await dismiss_by_input_source(db, user_id, entry.id)
            decisions = [
                JudgeDecision(new_index=i, match_id=None, merge_preferred=None)
                for i in range(len(result.items))
            ]
    else:
        decisions = [
            JudgeDecision(new_index=i, match_id=None, merge_preferred=None)
            for i in range(len(result.items))
        ]

    decisions_by_index = {d.new_index: d for d in decisions}
    counters = {
        "new_created": 0,
        "updated_in_place": 0,
        "skipped_pending": 0,
        "skipped_approved": 0,
        "skipped_dismissed": 0,
    }

    for i, item in enumerate(result.items):
        decision = decisions_by_index.get(i) or JudgeDecision(
            new_index=i, match_id=None, merge_preferred=None
        )
        match = next((s for s in existing if s.id == decision.match_id), None)

        if match is None:
            outcome = await materialize_or_stage_extracted_item(db, user_id, item, entry.id)
            if outcome.suggestion:
                counters["new_created"] += 1
            continue

        if match.status == "approved":
            counters["skipped_approved"] += 1
            continue
        if match.status == "dismissed":
            counters["skipped_dismissed"] += 1
            continue

        # match is pending
        if decision.merge_preferred == "new":
            await update_suggestion(
                db,
                match,
                {
                    "body_text": item.body_text,
                    "parsed_data": item.parsed_data,
                    "goal_id": item.goal_id,
                    "confidence": item.confidence,
                },
            )
            counters["updated_in_place"] += 1
        else:
            counters["skipped_pending"] += 1

    logger.info(
        "Extraction complete entry=%s user=%s created=%d updated=%d "
        "skipped_pending=%d skipped_approved=%d skipped_dismissed=%d",
        entry.id,
        user_id,
        counters["new_created"],
        counters["updated_in_place"],
        counters["skipped_pending"],
        counters["skipped_approved"],
        counters["skipped_dismissed"],
    )

    # Only log a judge audit entry when we actually called the judge
    if existing and result.items:
        await log_llm_call(
            db,
            user_id,
            "judge",
            f"{len(existing)} existing, {len(result.items)} new",
            counters,
            settings.simple_model,
            source_id=entry.id,
        )

    entry.extraction_status = "extracted"
    await db.flush()

    try:
        from app.domains.mental.service import complete_focus_habits_from_journal

        completed_habits = await complete_focus_habits_from_journal(db, user_id, entry)
        logger.info(
            "Journal focus habit auto-completion entry=%s user=%s count=%d",
            entry.id,
            user_id,
            completed_habits,
        )
    except Exception:
        logger.warning(
            "Journal focus habit auto-completion failed entry=%s user=%s",
            entry.id,
            user_id,
            exc_info=True,
        )

    write_effect(EffectResource.journal)
    write_effect(EffectResource.suggestions)
    return counters["new_created"] + counters["updated_in_place"]
