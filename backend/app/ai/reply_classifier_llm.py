"""Lightweight LLM call: 'classify this reply on a known task into actions'.

Used when the reply text doesn't match the keyword fast-path. The task is
already known, so this prompt only classifies intent — no candidate selection.
"""

from typing import Literal

from pydantic import BaseModel

from app.ai.llm import LiteLLMClient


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


async def classify_reply_with_llm(
    llm: LiteLLMClient, *, task_title: str, task_status: str, text: str
) -> list[_ReplyAction]:
    user = (
        f"Task: {task_title!r} (status: {task_status})\n"
        f"Reply: {text!r}\n"
        "Return JSON {actions: [...]}."
    )
    result = await llm.complete(
        user,
        response_model=_ReplyClassification,
        system_prompt=_SYSTEM,
        temperature=0.0,
    )
    return result.actions
