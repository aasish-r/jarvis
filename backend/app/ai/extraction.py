from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractionResult


class ExtractionEngine:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def extract(self, text: str, user_goals: list[dict] | None = None) -> ExtractionResult:
        """Extract structured data from unstructured text. Full implementation in Phase 2."""
        raise NotImplementedError("Extraction engine will be implemented in Phase 2")
