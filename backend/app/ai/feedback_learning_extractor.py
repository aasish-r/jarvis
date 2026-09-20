import logging
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.ai.llm import LLMClient
from app.ai.prompts import feedback_learning_prompt
from app.ai.runner import LLMTask, Prompt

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


@dataclass(frozen=True)
class _FeedbackLearningInput:
    block: dict
    feedback: dict


def _render_feedback_learning(payload: _FeedbackLearningInput) -> Prompt:
    system, user = feedback_learning_prompt(payload.block, payload.feedback)
    return Prompt(system=system, user=user)


_EXTRACT_LEARNING = LLMTask(
    render=_render_feedback_learning,
    response_model=LearningDraft,
)


class FeedbackLearningExtractor:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def extract(self, block: dict, feedback: dict) -> LearningDraft | None:
        note = (feedback.get("note") or "").strip()
        if not note:
            return None
        logger.info("Extracting learning from feedback note len=%d", len(note))
        try:
            draft = await _EXTRACT_LEARNING.run(
                self.llm, _FeedbackLearningInput(block=block, feedback=feedback)
            )
        except Exception:
            logger.exception("Feedback to learning extraction LLM call failed")
            return None
        if not draft.extracted or not draft.title.strip() or not draft.lesson.strip():
            return None
        return draft
