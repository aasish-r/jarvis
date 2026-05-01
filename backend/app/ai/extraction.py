from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt, triage_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult


class ExtractionEngine:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def triage(self, text: str) -> TriageResult:
        system, user = triage_prompt(text)
        return await self.llm.complete(user, response_model=TriageResult, system_prompt=system)

    async def extract_from_triage(
        self,
        text: str,
        triage: TriageResult,
        goals: list[dict] | None = None,
    ) -> FullExtractionResult:
        triaged_domains = triage.model_dump()
        has_any = any(triaged_domains.values())
        if not has_any:
            return FullExtractionResult(items=[])
        system, user = extraction_prompt(text, triaged_domains, goals or [])
        return await self.llm.complete(
            user, response_model=FullExtractionResult, system_prompt=system
        )

    async def run(
        self,
        text: str,
        goals: list[dict] | None = None,
    ) -> FullExtractionResult:
        triage = await self.triage(text)
        return await self.extract_from_triage(text, triage, goals)

    async def reparse(
        self,
        body_text: str,
        goals: list[dict] | None = None,
    ) -> ExtractedItem:
        system, user = reparse_prompt(body_text, goals or [])
        return await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)
