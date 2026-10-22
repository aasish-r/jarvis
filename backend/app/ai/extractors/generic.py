"""Generic extractor — every domain except meals."""

import logging
from datetime import date

from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult
from app.core.time import today as today_helper

logger = logging.getLogger(__name__)


async def _resolve_today(today: date | None, db, user_id: str | None) -> date:
    if today is not None:
        return today
    if db is not None and user_id:
        return await today_helper(db, user_id)
    # No tz context provided (legacy callers / non-DB tests): use server-local
    # date as a last-resort fallback. Production paths always wire `db`/`user_id`.
    from datetime import datetime as _dt

    return _dt.now().date()


class GenericExtractor:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def extract(
        self,
        text: str,
        triage: TriageResult,
        goals: list[dict] | None = None,
        today: date | None = None,
        active_tasks: list[dict] | None = None,
        wellbeing_context: dict | None = None,
        active_learnings: list[dict] | None = None,
        targets: list[str] | None = None,
        *,
        db=None,
        user_id: str | None = None,
    ) -> FullExtractionResult:
        # Drop nutrition from triage so the prompt skips meal schema
        triage_dict = triage.model_dump()
        triage_dict["has_nutrition"] = False
        if not any(triage_dict.values()):
            return FullExtractionResult(items=[])
        resolved_today = await _resolve_today(today, db, user_id)
        system, user = extraction_prompt(
            text,
            triage_dict,
            goals or [],
            today=resolved_today,
            active_tasks=active_tasks or [],
            wellbeing_context=wellbeing_context,
            active_learnings=active_learnings or [],
            targets=targets,
        )
        return await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )

    async def reparse(
        self,
        body_text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
        *,
        db=None,
        user_id: str | None = None,
    ) -> ExtractedItem:
        resolved_today = await _resolve_today(today, db, user_id)
        system, user = reparse_prompt(body_text, goals or [], today=resolved_today)
        return await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)
