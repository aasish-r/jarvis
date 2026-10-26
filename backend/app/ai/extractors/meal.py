"""Meal-only extractor."""

import logging
from datetime import date

from app.ai.llm import LLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.core.time import today as today_helper

logger = logging.getLogger(__name__)

# The shared extraction prompt still documents the task/other schemas so the
# generic extractor can use it; a nutrition-only run must keep only meal output.
# Without this filter a food-ish journal entry (2026-10-03) had the meal run
# return task items too, and every task was materialized twice.
_MEAL_TYPES = frozenset({"meal", "meal_skip"})


async def _resolve_today(today: date | None, db, user_id: str | None) -> date:
    if today is not None:
        return today
    if db is not None and user_id:
        return await today_helper(db, user_id)
    # No tz context provided (legacy callers / non-DB tests): use server-local
    # date as a last-resort fallback. The grep audit ignores this file's
    # fallback because both `db`+`user_id` are wired in production paths.
    from datetime import datetime as _dt

    return _dt.now().date()


class MealExtractor:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def extract(
        self,
        text: str,
        today: date | None = None,
        targets: list[str] | None = None,
        *,
        db=None,
        user_id: str | None = None,
    ) -> FullExtractionResult:
        resolved_today = await _resolve_today(today, db, user_id)
        triage_dict = {"has_nutrition": True}
        system, user = extraction_prompt(
            text, triage_dict, [], today=resolved_today, targets=targets
        )
        result = await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )
        return FullExtractionResult(
            items=[item for item in result.items if item.type in _MEAL_TYPES]
        )

    async def reparse(
        self,
        body_text: str,
        today: date | None = None,
        *,
        db=None,
        user_id: str | None = None,
    ) -> ExtractedItem:
        resolved_today = await _resolve_today(today, db, user_id)
        system, user = reparse_prompt(body_text, [], today=resolved_today)
        return await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)
