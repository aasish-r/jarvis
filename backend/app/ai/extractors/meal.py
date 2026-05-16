"""Meal-only extractor."""

import logging
from datetime import date

from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult

logger = logging.getLogger(__name__)


class MealExtractor:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def extract(
        self,
        text: str,
        today: date | None = None,
    ) -> FullExtractionResult:
        resolved_today = today or date.today()
        triage_dict = {"has_nutrition": True}
        system, user = extraction_prompt(text, triage_dict, [], today=resolved_today)
        return await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )

    async def reparse(
        self,
        body_text: str,
        today: date | None = None,
    ) -> ExtractedItem:
        resolved_today = today or date.today()
        system, user = reparse_prompt(body_text, [], today=resolved_today)
        return await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)
