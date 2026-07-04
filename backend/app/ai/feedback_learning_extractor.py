import logging

from pydantic import BaseModel, Field

from app.ai.llm import LiteLLMClient
from app.ai.prompts import feedback_learning_prompt

logger = logging.getLogger(__name__)


def derive_polarity(
    focus_rating: int | None,
    work_rating: int | None,
    missed_reason: str | None = None,
) -> str:
    if focus_rating is None or work_rating is None:
        if missed_reason in {"tired", "interrupted", "avoiding"}:
            return "drifted"
        return "noticed"

    avg = (focus_rating + work_rating) / 2
    if avg >= 4:
        return "followed"
    if avg <= 2.5:
        return "drifted"
    return "noticed"


class LearningDraft(BaseModel):
    extracted: bool
    title: str = ""
    lesson: str = ""
    trigger_pattern: str | None = None
    reframe: str | None = None
    jarvis_reminder: str | None = None
    tags: list[str] = Field(default_factory=list)


class FeedbackLearningExtractor:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def extract(self, block: dict, feedback: dict) -> LearningDraft | None:
        note = (feedback.get("note") or "").strip()
        if not note:
            return None
        system, user = feedback_learning_prompt(block, feedback)
        logger.info("Extracting learning from feedback note len=%d", len(note))
        try:
            draft = await self.llm.complete(
                user, response_model=LearningDraft, system_prompt=system
            )
        except Exception:
            logger.exception("Feedback to learning extraction LLM call failed")
            return None
        if not draft.extracted or not draft.title.strip() or not draft.lesson.strip():
            return None
        return draft
