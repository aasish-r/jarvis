"""Block feedback → a lesson, when the owner's note states one.

The owner's words are the quote the memory keeps; the model only decides whether
the note states a durable lesson and phrases it in one sentence.
"""

import logging
from dataclasses import dataclass

from pydantic import BaseModel

from app.ai.llm import LLMClient
from app.ai.prompts import feedback_lesson_prompt
from app.ai.runner import LLMTask, Prompt

logger = logging.getLogger(__name__)


class LessonDraft(BaseModel):
    extracted: bool
    lesson: str = ""


@dataclass(frozen=True)
class _FeedbackLessonInput:
    block: dict
    feedback: dict


def _render_feedback_lesson(payload: _FeedbackLessonInput) -> Prompt:
    system, user = feedback_lesson_prompt(payload.block, payload.feedback)
    return Prompt(system=system, user=user)


_EXTRACT_LESSON = LLMTask(
    render=_render_feedback_lesson,
    response_model=LessonDraft,
)


class FeedbackLessonExtractor:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def extract(self, block: dict, feedback: dict) -> LessonDraft | None:
        note = (feedback.get("note") or "").strip()
        if not note:
            return None
        logger.info("Extracting lesson from feedback note len=%d", len(note))
        try:
            draft = await _EXTRACT_LESSON.run(
                self.llm, _FeedbackLessonInput(block=block, feedback=feedback)
            )
        except Exception:
            logger.exception("Feedback to lesson extraction LLM call failed")
            return None
        if not draft.extracted or not draft.lesson.strip():
            return None
        return draft
