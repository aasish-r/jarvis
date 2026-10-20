import logging
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
from app.domains.settings.push import directness_guide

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


@dataclass(frozen=True)
class _NudgeInput:
    goal_name: str
    why: str
    trigger: Trigger
    last_progress_date: str | None
    push_level: int


def _render_nudge(payload: _NudgeInput) -> Prompt:
    why_line = f'why: "{payload.why}"' if payload.why else "why: (not provided)"
    last_line = (
        f"last progress: {payload.last_progress_date}"
        if payload.last_progress_date
        else "last progress: none"
    )
    user_msg = (
        f"goal: {payload.goal_name}\n"
        f"{why_line}\n"
        f"trigger: {payload.trigger}\n"
        f"{last_line}\n"
        f"push_level: {payload.push_level}/5\n\n"
        f"{directness_guide(payload.push_level)}"
    )
    return Prompt(system=COMPOSE_SYSTEM, user=user_msg)


_COMPOSE_NUDGE = LLMTask(render=_render_nudge, response_model=NudgeBody)


class GoalNudgeComposer:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def compose(
        self,
        goal_name: str,
        why: str,
        trigger: Trigger,
        last_progress_date: str | None,
        push_level: int,
    ) -> NudgeBody:
        logger.info("Composing goal nudge goal=%s trigger=%s", goal_name, trigger)
        return await _COMPOSE_NUDGE.run(
            self.llm,
            _NudgeInput(
                goal_name=goal_name,
                why=why,
                trigger=trigger,
                last_progress_date=last_progress_date,
                push_level=push_level,
            ),
        )
