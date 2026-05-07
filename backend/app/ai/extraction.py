import logging
from datetime import date

from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt, triage_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult
from app.ai.task_parser import TaskParser

logger = logging.getLogger(__name__)


class ExtractionEngine:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm
        self._task_parser = TaskParser(llm)

    async def triage(self, text: str) -> TriageResult:
        system, user = triage_prompt(text)
        result = await self.llm.complete(user, response_model=TriageResult, system_prompt=system)
        logger.info("Triage complete text_len=%d", len(text))
        return result

    async def extract_from_triage(
        self,
        text: str,
        triage: TriageResult,
        goals: list[dict] | None = None,
        today: date | None = None,
    ) -> FullExtractionResult:
        triaged_domains = triage.model_dump()
        has_any = any(triaged_domains.values())
        if not has_any:
            logger.info("Triage found no domains, skipping extraction")
            return FullExtractionResult(items=[])
        system, user = extraction_prompt(text, triaged_domains, goals or [])
        result = await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )
        logger.info("Extraction complete items=%d", len(result.items))

        # Post-process task items through TaskParser so that journal-extracted tasks
        # go through the same parsing pipeline as quick-add tasks (scheduled_date,
        # scheduled_time, priority, effort inference, etc.).
        resolved_today = today or date.today()
        for item in result.items:
            if item.type == "task":
                await self._enrich_task_item(item, goals or [], resolved_today)

        return result

    async def run(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
    ) -> FullExtractionResult:
        logger.info("Extraction pipeline starting text_len=%d", len(text))
        triage = await self.triage(text)
        return await self.extract_from_triage(text, triage, goals, today=today)

    async def reparse(
        self,
        body_text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
    ) -> ExtractedItem:
        logger.info("Reparse starting text_len=%d", len(body_text))
        system, user = reparse_prompt(body_text, goals or [])
        item = await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)

        if item.type == "task":
            resolved_today = today or date.today()
            await self._enrich_task_item(item, goals or [], resolved_today)

        return item

    async def _enrich_task_item(
        self,
        item: ExtractedItem,
        goals: list[dict],
        today: date,
    ) -> None:
        """Run a task item's body_text through TaskParser and replace parsed_data.

        TaskParser is the single source of truth for task fields regardless of
        whether the task came from quick-add or from journal extraction.
        """
        try:
            parsed = await self._task_parser.parse(
                item.body_text,
                goals=goals,
                today=str(today),
            )
        except Exception:
            logger.warning(
                "TaskParser enrichment failed for body_text=%.80s; keeping raw extraction",
                item.body_text,
            )
            return

        item.parsed_data = parsed.model_dump()
        # TaskParser's goal_id is authoritative if present; otherwise keep
        # whatever the extraction LLM suggested.
        if parsed.goal_id:
            item.goal_id = parsed.goal_id
