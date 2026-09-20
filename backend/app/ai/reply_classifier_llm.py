"""Lightweight LLM call: 'classify this reply on a known task into actions'.

Used when the reply text doesn't match the keyword fast-path. The task is
already known, so this prompt only classifies intent — no candidate selection.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt


class _ReplyAction(BaseModel):
    action: Literal["comment", "complete", "skip", "defer", "schedule"]
    body: str | None = None
    skip_reason: str | None = None
    defer_until: str | None = None
    defer_reason: str | None = None
    schedule_date: str | None = None
    schedule_time: str | None = None


class _ReplyClassification(BaseModel):
    actions: list[_ReplyAction]


_SYSTEM = """You classify a Telegram reply on a known task into one or more actions.
Choose actions from: comment, complete, skip, defer, schedule.
Return `comment` if intent is unclear or the message is informational.
A reply may contain multiple actions (e.g. "done, here's the receipt" = [complete, comment])."""


@dataclass(frozen=True)
class _ReplyInput:
    task_title: str
    task_status: str
    text: str


def _render_reply(payload: _ReplyInput) -> Prompt:
    user = (
        f"Task: {payload.task_title!r} (status: {payload.task_status})\n"
        f"Reply: {payload.text!r}\n"
        "Return JSON {actions: [...]}."
    )
    return Prompt(system=_SYSTEM, user=user)


_CLASSIFY_REPLY = LLMTask(
    render=_render_reply,
    response_model=_ReplyClassification,
    temperature=0.0,
)


async def classify_reply_with_llm(
    llm: LLMClient, *, task_title: str, task_status: str, text: str
) -> list[_ReplyAction]:
    result = await _CLASSIFY_REPLY.run(
        llm, _ReplyInput(task_title=task_title, task_status=task_status, text=text)
    )
    return result.actions
