import logging
from typing import Literal

from pydantic import BaseModel

from app.ai.llm import LiteLLMClient

logger = logging.getLogger(__name__)

Trigger = Literal["slippage", "reactivate_inactive", "activate_after_completion"]

COMPOSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Compose one short, warm sentence to nudge the user about a goal. "
    "Do not grade. Do not warn. Never shame.\n\n"
    "Trigger meanings:\n"
    "- slippage: no progress on this goal in a while — gently invite the user back\n"
    "- reactivate_inactive: a goal currently inactive — invite the user to pick it up\n"
    "- activate_after_completion: the user just finished a related goal — suggest this next one\n\n"
    "If a `why` is provided, weave it in naturally when it sharpens the nudge. "
    "Do not parrot the `why` verbatim. If `why` is empty, do not invent one.\n\n"
    'Return JSON: {"body_text": "<one sentence>"}'
)


class NudgeBody(BaseModel):
    body_text: str


class GoalNudgeComposer:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def compose(
        self,
        goal_name: str,
        why: str,
        trigger: Trigger,
        last_progress_date: str | None,
        push_level: int,
    ) -> NudgeBody:
        why_line = f'why: "{why}"' if why else "why: (not provided)"
        last_line = (
            f"last progress: {last_progress_date}" if last_progress_date else "last progress: none"
        )
        user_msg = (
            f"goal: {goal_name}\n"
            f"{why_line}\n"
            f"trigger: {trigger}\n"
            f"{last_line}\n"
            f"push_level: {push_level}/5"
        )
        logger.info("Composing goal nudge goal=%s trigger=%s", goal_name, trigger)
        return await self.llm.complete(
            user_msg, response_model=NudgeBody, system_prompt=COMPOSE_SYSTEM
        )
