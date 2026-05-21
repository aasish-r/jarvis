"""Generic extractor — every domain except meals."""

import logging
from datetime import date

from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult

logger = logging.getLogger(__name__)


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
    ) -> FullExtractionResult:
        # Drop nutrition from triage so the prompt skips meal schema
        triage_dict = triage.model_dump()
        triage_dict["has_nutrition"] = False
        if not any(triage_dict.values()):
            return FullExtractionResult(items=[])
        resolved_today = today or date.today()
        system, user = extraction_prompt(
            text,
            triage_dict,
            goals or [],
            today=resolved_today,
            active_tasks=active_tasks or [],
            wellbeing_context=wellbeing_context,
        )
        return await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )

    async def reparse(
        self,
        body_text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
    ) -> ExtractedItem:
        resolved_today = today or date.today()
        system, user = reparse_prompt(body_text, goals or [], today=resolved_today)
        return await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)
