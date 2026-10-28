"""Read Capability over the review bell (T3/#302).

The user sees a suggestion count and a bell list in the UI; until #302 the
Assistant claimed ignorance of it. This is a pure read over
``app.domains.suggestions.service.list_pending`` — the same filters the bell
uses (retired types hidden, expired coaching items hidden, check-backs whose task
is no longer open dropped) — returning the pending count and one line per item.
Approve/dismiss stay UI gestures: there is no write Capability here.
"""

from __future__ import annotations

from datetime import date as DateType

from pydantic import BaseModel

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.core.time import to_local, user_tz
from app.domains.suggestions import service as suggestions_service

_ONE_LINE_LIMIT = 140


def _one_line(text: str, limit: int = _ONE_LINE_LIMIT) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


class SuggestionsListInput(BaseModel):
    """No arguments: the bell is always the user's whole pending review list."""


class SuggestionRead(BaseModel):
    id: str
    type: str
    title: str
    created_date: DateType | None = None


class SuggestionsListOutput(BaseModel):
    count: int
    items: list[SuggestionRead]
    text: str


@typed_runner(SuggestionsListInput)
async def _run_list(context: CapabilityContext, params: SuggestionsListInput) -> CapabilityResult:
    pending = await suggestions_service.list_pending(context.db, context.user_id)
    tz = await user_tz(context.db, context.user_id)
    items = [
        SuggestionRead(
            id=suggestion.id,
            type=suggestion.type,
            title=_one_line(suggestion.body_text),
            created_date=(
                to_local(suggestion.created_at, tz).date()
                if suggestion.created_at is not None
                else None
            ),
        )
        for suggestion in pending
    ]
    if items:
        lines = [
            f"- [{item.type}] {item.title}"
            + (f" (added {item.created_date.isoformat()})" if item.created_date else "")
            for item in items
        ]
        text = (
            f"{len(items)} suggestion{'s' if len(items) != 1 else ''} "
            f"{'are' if len(items) != 1 else 'is'} waiting for review in the bell:\n\n"
            + "\n".join(lines)
        )
    else:
        text = "Nothing is waiting for review in the bell."
    output = SuggestionsListOutput(count=len(items), items=items, text=text)
    return CapabilityResult(output=output.model_dump(mode="json"))


suggestions_list_capability = Capability(
    name="suggestions.list",
    description=(
        "Read the pending review bell: the count plus one line per waiting item "
        "(type, title, date), with the same filters the bell uses. Read-only; "
        "approve or dismiss only in the UI."
    ),
    input_schema=SuggestionsListInput,
    output_schema=SuggestionsListOutput,
    permission_scope=PermissionScope.read,
    run=_run_list,
)
