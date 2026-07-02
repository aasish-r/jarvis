"""Extraction orchestrator — fans out to per-domain extractors."""

import asyncio
import logging
from collections import defaultdict
from datetime import date

from sqlalchemy import select

from app.ai.extractors.generic import GenericExtractor
from app.ai.extractors.meal import MealExtractor
from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, triage_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult
from app.core.time import today as today_helper
from app.domains.learnings.models import Learning, LearningEvidence

logger = logging.getLogger(__name__)


async def _active_learnings_context(db, user_id: str) -> list[dict]:
    learnings_result = await db.execute(
        select(Learning)
        .where(Learning.user_id == user_id, Learning.status == "active")
        .order_by(Learning.updated_at.desc())
    )
    learnings = list(learnings_result.scalars().all())
    if not learnings:
        return []

    learning_ids = [learning.id for learning in learnings]
    evidence_result = await db.execute(
        select(LearningEvidence)
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id.in_(learning_ids),
        )
        .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
    )
    recent_by_learning: dict[str, list[dict]] = defaultdict(list)
    for evidence in evidence_result.scalars().all():
        items = recent_by_learning[evidence.learning_id]
        if len(items) >= 3:
            continue
        items.append(
            {
                "polarity": evidence.polarity,
                "summary": evidence.summary,
                "occurred_on": evidence.occurred_on.isoformat(),
            }
        )

    return [
        {
            "id": learning.id,
            "title": learning.title,
            "lesson": learning.lesson,
            "trigger_pattern": learning.trigger_pattern,
            "reframe": learning.reframe,
            "jarvis_reminder": learning.jarvis_reminder,
            "recent_evidence": recent_by_learning.get(learning.id, []),
        }
        for learning in learnings
    ]


class ExtractionEngine:
    def __init__(self, llm: LiteLLMClient):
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
        public ``run`` entrypoint now fans out to per-domain extractors.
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
        logger.info("Extraction complete items=%d", len(result.items))
        return result

    async def run(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
        *,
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
                active_learnings = await _active_learnings_context(db, user_id)
            except Exception:
                logger.exception("Failed to load learnings context user=%s", user_id)
                active_learnings = []

        tasks: list = []
        if triage.has_nutrition:
            tasks.append(self.meal_extractor.extract(text, today, db=db, user_id=user_id))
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
                    db=db,
                    user_id=user_id,
                )
            )

        results = await asyncio.gather(*tasks, return_exceptions=False)
        items = [item for r in results for item in r.items]
        logger.info("Extraction complete items=%d", len(items))
        return FullExtractionResult(items=items)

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
