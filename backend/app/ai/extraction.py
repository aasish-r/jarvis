"""Extraction orchestrator — fans out to per-domain extractors."""

import asyncio
import logging
from datetime import date

from app.ai.extractors.generic import GenericExtractor
from app.ai.extractors.meal import MealExtractor
from app.ai.llm import LLMClient
from app.ai.prompts import EXTRACTION_ITEM_TYPES, extraction_prompt, triage_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult
from app.core.time import today as today_helper
from app.domains.learnings.service import active_learnings_context

logger = logging.getLogger(__name__)


def _drop_unknown_item_types(result: FullExtractionResult) -> FullExtractionResult:
    """Keep only items whose type the prompt actually offered.

    The model is asked for one of ``EXTRACTION_ITEM_TYPES`` but can return
    anything: on 2026-10-26 it echoed the triage flag ``journal_reflection``
    back as an item type, and the materializer registry raised "Unknown
    extraction type", aborting the entry's whole run (500 on a manual rebuild).
    A hallucinated type is worth at most that item, so filter it here — the
    boundary where untrusted LLM output enters — and log what was dropped.
    """
    rejected = [item for item in result.items if item.type not in EXTRACTION_ITEM_TYPES]
    if rejected:
        logger.warning(
            "Dropping %d extracted item(s) with unknown type(s): %s",
            len(rejected),
            sorted({item.type for item in rejected}),
        )
    result.items = [item for item in result.items if item.type in EXTRACTION_ITEM_TYPES]
    return result


class ExtractionEngine:
    def __init__(self, llm: LLMClient):
        self.llm = llm
        self.meal_extractor = MealExtractor(llm)
        self.generic_extractor = GenericExtractor(llm)

    async def triage(self, text: str) -> TriageResult:
        system, user = triage_prompt(text)
        result = await self.llm.complete(
            user, response_model=TriageResult, system_prompt=system, temperature=0
        )
        logger.info("Triage complete text_len=%d result=%s", len(text), result.model_dump())
        return result

    async def extract_from_triage(
        self,
        text: str,
        triage: TriageResult,
        goals: list[dict] | None = None,
        today: date | None = None,
        active_tasks: list[dict] | None = None,
        wellbeing_context: dict | None = None,
        active_learnings: list[dict] | None = None,
        *,
        db=None,
        user_id: str | None = None,
    ) -> FullExtractionResult:
        """Backward-compatible single-call extraction (uses combined prompt).

        Preserved for callers/tests that exercised the pre-fanout pipeline. The
        public ``run`` entrypoint fans out to per-domain extractors, which own
        the delta ``targets`` themselves.
        """
        triaged_domains = triage.model_dump()
        if not any(triaged_domains.values()):
            logger.info("Triage found no domains, skipping extraction")
            return FullExtractionResult(items=[])
        if today is not None:
            resolved_today = today
        elif db is not None and user_id:
            resolved_today = await today_helper(db, user_id)
        else:
            # Legacy fallback for tests that pass neither `today` nor db/user_id.
            from datetime import datetime as _dt

            resolved_today = _dt.now().date()
        system, user = extraction_prompt(
            text,
            triaged_domains,
            goals or [],
            today=resolved_today,
            active_tasks=active_tasks or [],
            wellbeing_context=wellbeing_context,
            active_learnings=active_learnings or [],
        )
        result = await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )
        result = _drop_unknown_item_types(result)
        logger.info("Extraction complete items=%d", len(result.items))
        return result

    async def run(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
        *,
        targets: list[str] | None = None,
        db=None,
        user_id: str | None = None,
    ) -> FullExtractionResult:
        logger.info("Extraction pipeline starting text_len=%d", len(text))
        triage = await self.triage(text)
        triage_dict = triage.model_dump()
        if not any(triage_dict.values()):
            logger.info("Triage found no domains, skipping extraction")
            return FullExtractionResult(items=[])

        active_tasks: list[dict] = []
        if triage.has_task_action and db is not None and user_id:
            from app.ai.active_tasks_context import get_active_tasks_context

            try:
                active_tasks = await get_active_tasks_context(db, user_id)
            except Exception:
                logger.exception("Failed to load active tasks context user=%s", user_id)
                active_tasks = []

        # V3 wellbeing grounding: when the user is reflecting on their day,
        # surface how they actually spent attention so extractors (especially
        # goal_progress) can ground claims like "scrolled too much" in real
        # category minutes. Late-bound import keeps V1-only users on the
        # original code path.
        wellbeing_context: dict | None = None
        if triage.has_journal_reflection and db is not None and user_id:
            try:
                from app.domains.wellbeing.service import summary as wellbeing_summary

                today_d = await today_helper(db, user_id)
                ws = await wellbeing_summary(db, user_id, today_d, today_d)
                if ws["totals"]["active_seconds"] > 0:
                    wellbeing_context = {
                        "active_minutes": ws["totals"]["active_seconds"] // 60,
                        "by_category": ws["by_category"],
                    }
            except Exception:
                logger.exception("Failed to load wellbeing context user=%s", user_id)

        active_learnings: list[dict] = []
        if triage.has_journal_reflection and db is not None and user_id:
            try:
                active_learnings = await active_learnings_context(db, user_id)
            except Exception:
                logger.exception("Failed to load learnings context user=%s", user_id)
                active_learnings = []

        if targets is not None and targets == [text.strip()]:
            # Whole-entry run: identical to the pre-delta prompt.
            targets = None
        if targets is not None:
            # Delta run: full entry as context, only the target segments as
            # extraction targets. Both fan-out extractors render the same
            # target-aware prompt, so specialized extraction (e.g. meals) is
            # preserved on delta runs too.
            logger.info("Extraction delta targets=%d", len(targets))

        tasks: list = []
        if triage.has_nutrition:
            tasks.append(
                self.meal_extractor.extract(text, today, targets=targets, db=db, user_id=user_id)
            )
        if any(v for k, v in triage_dict.items() if k != "has_nutrition"):
            tasks.append(
                self.generic_extractor.extract(
                    text,
                    triage,
                    goals,
                    today,
                    active_tasks=active_tasks,
                    wellbeing_context=wellbeing_context,
                    active_learnings=active_learnings,
                    targets=targets,
                    db=db,
                    user_id=user_id,
                )
            )

        results = await asyncio.gather(*tasks, return_exceptions=False)
        items = [item for r in results for item in r.items]
        result = _drop_unknown_item_types(FullExtractionResult(items=items))
        logger.info("Extraction complete items=%d", len(result.items))
        return result

    async def reparse(
        self,
        body_text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
    ) -> ExtractedItem:
        # Route by content: if body_text looks meal-ish, use MealExtractor; else generic.
        meal_keywords = (
            "ate",
            "meal",
            "lunch",
            "dinner",
            "breakfast",
            "snack",
            "kcal",
            "cal",
            "g protein",
        )
        if any(k in body_text.lower() for k in meal_keywords):
            return await self.meal_extractor.reparse(body_text, today)
        return await self.generic_extractor.reparse(body_text, goals, today)
