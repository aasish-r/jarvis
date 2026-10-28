"""The extraction pipeline: typed prompts in, typed items out.

This replaces the deleted ``ExtractionEngine`` + ``extractors/`` fan-out with a
plain function pipeline. There is no engine object and no per-domain extractor:
one triage call decides which domains an entry touches, one extraction call
reads the entry (or the delta target segments), and the result is validated
against the typed item schema (:mod:`app.ai.extraction_items`) at the boundary
where untrusted model output enters. A malformed or invented item is dropped
there, never raised — one bad item costs that item, not the entry's run.

The prompt text is unchanged (``app.ai.prompts``): semantic extraction quality
is owned by ADR-0040, and phase B of #311 only types the output/schema boundary.
The meal-only call remains because a meal description parsed by the Assistant's
``nutrition.log`` Capability must not return task items; it shares the same
prompt and the same typed gate.
"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.enrich import enrich_meal_extractions
from app.ai.extraction_items import coerce_extracted_items, validate_item
from app.ai.llm import LLMClient, get_llm_client
from app.ai.prompts import (
    EXTRACTION_ITEM_TYPES,
    extraction_prompt,
    reparse_prompt,
    triage_prompt,
)
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult
from app.config import settings
from app.core.time import today as user_today

logger = logging.getLogger(__name__)

#: The meal-only prompt must keep only meal output, even though the shared
#: extraction prompt documents every schema.
MEAL_ITEM_TYPES = frozenset({"meal", "meal_skip"})


async def _resolve_today(today: date | None, db: AsyncSession | None, user_id: str | None) -> date:
    if today is not None:
        return today
    if db is not None and user_id:
        return await user_today(db, user_id)
    # No tz context provided (legacy callers / non-DB tests): server-local date.
    # Production paths always wire ``db``/``user_id``.
    from datetime import datetime

    return datetime.now().date()


async def _triage(llm: LLMClient, text: str) -> TriageResult:
    system, user = triage_prompt(text)
    result = await llm.complete(
        user, response_model=TriageResult, system_prompt=system, temperature=0
    )
    logger.info("Triage complete text_len=%d result=%s", len(text), result.model_dump())
    return result


async def _gather_context(
    db: AsyncSession | None,
    user_id: str | None,
    triage: TriageResult,
    resolved_today: date,
) -> dict:
    """The grounding blocks the extraction prompt may use (best-effort)."""
    active_tasks: list[dict] = []
    wellbeing_context: dict | None = None
    active_learnings: list[dict] = []

    if triage.has_task_action and db is not None and user_id:
        from app.ai.active_tasks_context import get_active_tasks_context

        try:
            active_tasks = await get_active_tasks_context(db, user_id)
        except Exception:
            logger.exception("Failed to load active tasks context user=%s", user_id)
            active_tasks = []

    if triage.has_journal_reflection and db is not None and user_id:
        try:
            from app.domains.wellbeing.service import summary as wellbeing_summary

            ws = await wellbeing_summary(db, user_id, resolved_today, resolved_today)
            if ws["totals"]["active_seconds"] > 0:
                wellbeing_context = {
                    "active_minutes": ws["totals"]["active_seconds"] // 60,
                    "by_category": ws["by_category"],
                }
        except Exception:
            logger.exception("Failed to load wellbeing context user=%s", user_id)

        try:
            from app.domains.learnings.service import active_learnings_context

            active_learnings = await active_learnings_context(db, user_id)
        except Exception:
            logger.exception("Failed to load learnings context user=%s", user_id)
            active_learnings = []

    return {
        "active_tasks": active_tasks,
        "wellbeing_context": wellbeing_context,
        "active_learnings": active_learnings,
    }


async def extract_items(
    db: AsyncSession,
    user_id: str,
    text: str,
    *,
    goals: list[dict] | None = None,
    today: date | None = None,
    targets: list[str] | None = None,
    llm: LLMClient | None = None,
) -> FullExtractionResult:
    """Run triage + extraction for one entry and return its typed items.

    ``targets`` is the delta segment list: the full entry stays in the prompt as
    context but only the target segments may produce items. ``targets ==
    [text.strip()]`` means a whole-entry run and is treated like no targets.
    """
    llm = llm or get_llm_client(settings.extraction_model)
    resolved_today = await _resolve_today(today, db, user_id)

    logger.info("Extraction pipeline starting text_len=%d", len(text))
    triage = await _triage(llm, text)
    triage_dict = triage.model_dump()
    if not any(triage_dict.values()):
        logger.info("Triage found no domains, skipping extraction")
        return FullExtractionResult(items=[])

    if targets is not None and targets == [text.strip()]:
        targets = None
    if targets is not None:
        logger.info("Extraction delta targets=%d", len(targets))

    context = await _gather_context(db, user_id, triage, resolved_today)
    system, user = extraction_prompt(
        text,
        triage_dict,
        goals or [],
        today=resolved_today,
        active_tasks=context["active_tasks"],
        wellbeing_context=context["wellbeing_context"],
        active_learnings=context["active_learnings"],
        targets=targets,
    )
    result = await llm.complete(user, response_model=FullExtractionResult, system_prompt=system)
    result.items = coerce_extracted_items(result.items, source_date=resolved_today)
    logger.info("Extraction complete items=%d", len(result.items))
    return result


async def extract_meal_items(
    db: AsyncSession,
    user_id: str,
    text: str,
    *,
    today: date | None = None,
    llm: LLMClient | None = None,
) -> list[ExtractedItem]:
    """The meal-only parse behind ``nutrition.log``'s description path.

    Returns only ``meal``/``meal_skip`` items (a food-ish description must never
    stage a task), each validated against the typed meal schema.
    """
    llm = llm or get_llm_client(settings.extraction_model)
    resolved_today = await _resolve_today(today, db, user_id)
    system, user = extraction_prompt(text, {"has_nutrition": True}, [], today=resolved_today)
    result = await llm.complete(user, response_model=FullExtractionResult, system_prompt=system)
    items = [
        item
        for item in coerce_extracted_items(result.items, source_date=resolved_today)
        if item.type in MEAL_ITEM_TYPES
    ]
    return items


async def enrich_meal_items(
    db: AsyncSession,
    user_id: str,
    items: list[ExtractedItem],
    *,
    llm: LLMClient | None = None,
) -> list[ExtractedItem]:
    """Shared enrichment seam (macros/calories) for the journal + fitness paths."""
    return await enrich_meal_extractions(
        db,
        user_id,
        items,
        llm=llm,
        usda_api_key=getattr(settings, "usda_api_key", "") or "",
    )


def is_known_item_type(item_type: str) -> bool:
    return item_type in EXTRACTION_ITEM_TYPES


async def reparse_item(
    db: AsyncSession,
    user_id: str,
    text: str,
    *,
    goals: list[dict] | None = None,
    today: date | None = None,
    llm: LLMClient | None = None,
) -> ExtractedItem:
    """Re-parse one edited suggestion body; raises ``ValueError`` if untypable."""
    llm = llm or get_llm_client(settings.extraction_model)
    resolved_today = await _resolve_today(today, db, user_id)
    system, user = reparse_prompt(text, goals or [], today=resolved_today)
    result = await llm.complete(user, response_model=ExtractedItem, system_prompt=system)
    if result.type not in EXTRACTION_ITEM_TYPES:
        raise ValueError(f"Unknown extraction type: {result.type}")
    validate_item(
        result.type,
        result.parsed_data,
        result.body_text,
        goal_id=result.goal_id,
        source_date=resolved_today,
    )
    return result
