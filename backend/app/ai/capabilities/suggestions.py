"""Capabilities over the review bell.

``suggestions.list`` is the read (T3/#302): the pending bell through the same
service filters the UI uses. The write capabilities are the rail-native review
(the bell item opens in the Conversation): the user can change it, approve it, or
dismiss it by chatting, with the same staged row the Pane edits.

Every write returns the refreshed ``suggestions.review`` View Reference, so the
Pane updates from the turn itself, and the one shared builder
(:func:`suggestion_review_view`) keeps the wire payload identical to the seed
route's. ``suggestions.restore`` is the hidden, lenient undo: it restores the
snapshot an update replaced, or re-pends a dismissed row, and never raises when
the suggestion has already moved on (the likely order is "change it", then
approve — an undo after that must be a quiet no-op, not a 500).

The focused suggestion ("this"/"it") is resolved from the latest
``suggestions.review`` View Reference in the active Conversation: the model sees
message content only, so the server carries the identity instead of trusting the
model to echo an id it cannot see.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.core.time import to_local, user_tz
from app.domains.conversation import service as conversation_service
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions import service as suggestions_service
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.schemas import SuggestionFieldsEdit, SuggestionResponse

_ONE_LINE_LIMIT = 140

SUGGESTION_REVIEW_COMPONENT_ID = "suggestions.review"


def _one_line(text: str, limit: int = _ONE_LINE_LIMIT) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def _suggestion_title(suggestion: Suggestion) -> str:
    """The suggestion's short name: the parsed title, else the card's sentence."""
    return str((suggestion.parsed_data or {}).get("title") or suggestion.body_text)


def suggestion_review_view(suggestion: Suggestion) -> ViewReference:
    """The View Reference that puts the suggestion-review Pane in the panel.

    The one builder shared by the seed route and every write capability, so the
    payload shape cannot drift between "open a suggestion" and "change it". The
    snapshot is the same ``SuggestionResponse`` the REST list returns; the
    reference names (``goal_name``) ride it when the loading
    helper attached them (the Pane is self-contained: there is no per-id
    suggestion GET route).
    """
    snapshot = SuggestionResponse.model_validate(suggestion).model_dump(mode="json")
    return render(SUGGESTION_REVIEW_COMPONENT_ID, params={"suggestion": snapshot})


# --- Focus resolution --------------------------------------------------------


async def _focused_suggestion(
    db: AsyncSession, user_id: str, suggestion_id: str | None
) -> Suggestion:
    """Load the suggestion a chat write is about, or raise a model-readable error.

    An explicit id wins. Otherwise the newest ``suggestions.review`` reference in
    the active Conversation names the open Pane, and the row is re-read (never a
    stale snapshot): a resolved row is not an editable target.
    """
    if suggestion_id is not None:
        suggestion = await suggestions_service.get_suggestion_with_goal(db, user_id, suggestion_id)
        if suggestion is None:
            raise ValueError(f"No suggestion with id '{suggestion_id}'.")
    else:
        suggestion = await _resolve_focused_suggestion(db, user_id)
        if suggestion is None:
            raise ValueError("No suggestion is open. Ask the user to open one from the bell first.")
    if suggestion.status != "pending":
        raise ValueError(f"Suggestion is already {suggestion.status}.")
    return suggestion


async def _resolve_focused_suggestion(db: AsyncSession, user_id: str) -> Suggestion | None:
    """The pending suggestion whose review Pane is the latest rendered view.

    The Pane is the only record of "what is open" the server has (there is no
    per-id GET route), so the ACTIVE Panel Set is read back: the newest
    view-bearing assistant message decides it, the same rule the web shell uses.
    A later view-bearing turn closes the review (returns ``None``), as does a
    cleared conversation or a reference to a resolved row; the capabilities then
    report "no suggestion is open".
    """
    found = await conversation_service.find_active_view_reference(
        db, user_id, component_id=SUGGESTION_REVIEW_COMPONENT_ID
    )
    if found is None:
        return None
    _message, reference = found
    params = reference.get("params") or {}
    suggestion = params.get("suggestion") or {}
    suggestion_id = suggestion.get("id")
    if not isinstance(suggestion_id, str) or not suggestion_id:
        return None
    loaded = await suggestions_service.get_suggestion_with_goal(db, user_id, suggestion_id)
    if loaded is None or loaded.status != "pending":
        return None
    return loaded


# --- suggestions.list (T3/#302) ---------------------------------------------


class SuggestionsListInput(BaseModel):
    """No arguments: the bell is always the user's whole pending review list."""


class SuggestionRead(BaseModel):
    id: str
    type: str
    title: str
    created_date: date | None = None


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


# --- suggestions.update ------------------------------------------------------


class UpdateSuggestionInput(SuggestionFieldsEdit):
    """The staged suggestion's editable fields; omitted keys are left alone.

    Inherits the field-edit payload the Pane's direct edit uses, so a chat edit
    and a Pane edit validate against the same model. An explicit ``null`` clears
    a field (notably ``repeat: null`` stops the planned repeat).
    """

    suggestion_id: str | None = Field(
        default=None,
        description="Id of the suggestion; omit for the one open in this conversation.",
    )


class UpdateSuggestionOutput(BaseModel):
    suggestion_id: str
    type: str
    title: str


@typed_runner(UpdateSuggestionInput)
async def _run_update(
    context: CapabilityContext, params: UpdateSuggestionInput
) -> CapabilityResult:
    data = params.model_dump(exclude_unset=True)
    suggestion_id = data.pop("suggestion_id", None)
    suggestion = await _focused_suggestion(context.db, context.user_id, suggestion_id)
    if suggestion.type != "task":
        raise ValueError(
            "Only task suggestions can be edited field by field; "
            f"this is a {suggestion.type} suggestion."
        )
    # Snapshot the pre-edit columns so the hidden restore can put them back
    # (mirrors memory.update's self-undo).
    snapshot = {
        "suggestion_id": suggestion.id,
        "body_text": suggestion.body_text,
        "parsed_data": dict(suggestion.parsed_data or {}),
        "goal_id": suggestion.goal_id,
    }
    updated = await suggestions_service.update_task_suggestion_fields(
        context.db,
        context.user_id,
        suggestion.id,
        {key: value for key, value in data.items()},
    )
    output = UpdateSuggestionOutput(
        suggestion_id=updated.id,
        type=updated.type,
        title=_suggestion_title(updated),
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[suggestion_review_view(updated)],
        undo=UndoSpec(capability="suggestions.restore", params=snapshot),
    )


update_suggestion_capability = Capability(
    name="suggestions.update",
    label="Edit suggestion",
    description=(
        "Change a staged bell suggestion the user is reviewing before they approve "
        "it ('make it repeat daily', 'set priority to 2', 'schedule it tomorrow', "
        "'rename it', 'move the due date'). Task suggestions only: title, "
        "description, priority, estimate, effort, due/scheduled date and time, or "
        "repeat. Omit suggestion_id for the suggestion open in this conversation. "
        "Applies immediately; undoable."
    ),
    input_schema=UpdateSuggestionInput,
    output_schema=UpdateSuggestionOutput,
    permission_scope=PermissionScope.write,
    run=_run_update,
    summarize=lambda params: "Updated the suggestion",
)


# --- suggestions.approve -----------------------------------------------------


class ApproveSuggestionInput(BaseModel):
    suggestion_id: str | None = Field(
        default=None,
        description="Id of the suggestion; omit for the one open in this conversation.",
    )


class ApproveSuggestionOutput(BaseModel):
    """The approve echo, mirroring the service payload the REST route returns.

    A word-created row reports ``created_id``; a no-row create (a future-start or
    quota repeating task) reports the series identity additively, so the model can
    say what actually happened instead of claiming a task was created.
    """

    suggestion_id: str
    table: str
    created_id: str | None = None
    series_id: str | None = None
    repeat_label: str | None = None
    first_occurrence_date: date | None = None
    period_start: date | None = None
    period_end: date | None = None
    target_count: int | None = None
    dispatched: bool | None = None
    text: str


def _iso_date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _approve_text(created: dict, table: str) -> str:
    """The one-line outcome the model can relay after an approval."""
    if created.get("dispatched") is False:
        return (
            "Approved the suggestion, but its task action was not dispatched; "
            "it needs the user's review."
        )
    if created.get("id") is not None:
        return f"Approved the suggestion and created the {table} record."
    if created.get("period_start") is not None:
        return (
            f"Approved the suggestion and created a {created.get('repeat_label') or 'quota'} "
            f"quota for the period starting {created.get('period_start')}; no task row "
            "exists until you log a completion."
        )
    if created.get("first_occurrence_date") is not None:
        return (
            "Approved the suggestion and created a "
            f"{created.get('repeat_label') or 'repeating'} schedule starting "
            f"{created.get('first_occurrence_date')}; no task row exists until that day."
        )
    return f"Approved the suggestion ({table})."


@typed_runner(ApproveSuggestionInput)
async def _run_approve(
    context: CapabilityContext, params: ApproveSuggestionInput
) -> CapabilityResult:
    suggestion = await _focused_suggestion(context.db, context.user_id, params.suggestion_id)
    if suggestion.type == coaching_suggestions.COACHING_CHECK_BACK:
        raise ValueError("A check-back is opened, not approved; answer it from the conversation.")
    created = await suggestions_service.approve_suggestion(context.db, suggestion)
    table = str(created.get("table") or "")
    target_count = created.get("target_count")
    dispatched = created.get("dispatched")
    output = ApproveSuggestionOutput(
        suggestion_id=suggestion.id,
        table=table,
        created_id=created.get("id"),
        series_id=created.get("series_id"),
        repeat_label=created.get("repeat_label"),
        first_occurrence_date=_iso_date(created.get("first_occurrence_date")),
        period_start=_iso_date(created.get("period_start")),
        period_end=_iso_date(created.get("period_end")),
        target_count=target_count if isinstance(target_count, int) else None,
        dispatched=dispatched if isinstance(dispatched, bool) else None,
        text=_approve_text(created, table),
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[suggestion_review_view(suggestion)],
    )


approve_suggestion_capability = Capability(
    name="suggestions.approve",
    label="Approve suggestion",
    description=(
        "Approve the staged bell suggestion the user is reviewing ('approve it', "
        "'looks right', 'yes'). Materializes it into its owning domain — a "
        "repeating task when it carries a repeat rule. Omit suggestion_id for the "
        "suggestion open in this conversation. No undo: approving is the user's "
        "explicit instruction, and the created record is edited or deleted in its "
        "own surface (the whole-task undo lives there)."
    ),
    input_schema=ApproveSuggestionInput,
    output_schema=ApproveSuggestionOutput,
    permission_scope=PermissionScope.write,
    run=_run_approve,
    summarize=lambda params: "Approved the suggestion",
)


# --- suggestions.dismiss -----------------------------------------------------


class DismissSuggestionInput(BaseModel):
    suggestion_id: str | None = Field(
        default=None,
        description="Id of the suggestion; omit for the one open in this conversation.",
    )


class DismissSuggestionOutput(BaseModel):
    suggestion_id: str
    status: str


@typed_runner(DismissSuggestionInput)
async def _run_dismiss(
    context: CapabilityContext, params: DismissSuggestionInput
) -> CapabilityResult:
    suggestion = await _focused_suggestion(context.db, context.user_id, params.suggestion_id)
    await suggestions_service.dismiss_suggestion(context.db, suggestion)
    output = DismissSuggestionOutput(suggestion_id=suggestion.id, status=suggestion.status)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[suggestion_review_view(suggestion)],
        undo=UndoSpec(
            capability="suggestions.restore",
            params={"suggestion_id": suggestion.id, "reopen": True},
        ),
    )


dismiss_suggestion_capability = Capability(
    name="suggestions.dismiss",
    label="Dismiss suggestion",
    description=(
        "Dismiss the staged bell suggestion the user is reviewing ('dismiss it', "
        "'not now', 'skip it') so it leaves the bell without being applied. Omit "
        "suggestion_id for the suggestion open in this conversation. Undoable."
    ),
    input_schema=DismissSuggestionInput,
    output_schema=DismissSuggestionOutput,
    permission_scope=PermissionScope.write,
    run=_run_dismiss,
    summarize=lambda params: "Dismissed the suggestion",
)


# --- suggestions.restore (hidden: undo of update/dismiss) --------------------


class RestoreSuggestionInput(BaseModel):
    """Put a suggestion back: a snapshot (undo of an edit) or ``reopen`` (undo of dismiss).

    Lenient by design: a suggestion that has since been approved, dismissed or
    deleted is a quiet no-write result, because the undo affordance can outlive
    the state it would restore.
    """

    suggestion_id: str = Field(description="Id of the suggestion to restore.")
    body_text: str | None = Field(
        default=None,
        description="Snapshot: the card text to put back, when restoring an edit.",
    )
    parsed_data: dict[str, Any] | None = Field(
        default=None,
        description="Snapshot: the parsed fields to put back, when restoring an edit.",
    )
    goal_id: str | None = Field(
        default=None,
        description="Snapshot: the goal link to put back, when restoring an edit.",
    )
    reopen: bool = Field(
        default=False,
        description="Re-pend a dismissed suggestion (undo of dismiss).",
    )


class RestoreSuggestionOutput(BaseModel):
    suggestion_id: str
    status: str
    restored: bool


@typed_runner(RestoreSuggestionInput)
async def _run_restore(
    context: CapabilityContext, params: RestoreSuggestionInput
) -> CapabilityResult:
    data = params.model_dump(exclude_unset=True)
    suggestion_id = str(data.pop("suggestion_id"))
    reopen = bool(data.pop("reopen", False))
    snapshot = data
    suggestion = await suggestions_service.get_suggestion(
        context.db, context.user_id, suggestion_id
    )
    if suggestion is None:
        output = RestoreSuggestionOutput(
            suggestion_id=suggestion_id, status="missing", restored=False
        )
        return CapabilityResult(output=output.model_dump(mode="json"))
    restored = await suggestions_service.restore_suggestion(
        context.db, suggestion, snapshot=snapshot, reopen=reopen
    )
    output = RestoreSuggestionOutput(
        suggestion_id=suggestion.id,
        status=suggestion.status,
        restored=restored,
    )
    # A restored suggestion can be dismissed again; a no-write restore has nothing
    # to reverse, and the conversation route reads ``restored`` to keep its Undo
    # marker honest.
    undo = (
        UndoSpec(capability="suggestions.dismiss", params={"suggestion_id": suggestion.id})
        if restored and suggestion.status == "pending"
        else None
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[suggestion_review_view(suggestion)] if restored else [],
        undo=undo,
    )


restore_suggestion_capability = Capability(
    name="suggestions.restore",
    description=(
        "Internal: put a bell suggestion back — undo a field edit from its captured "
        "snapshot, or re-pend a dismissed suggestion. Quiet no-op once the "
        "suggestion has moved on."
    ),
    input_schema=RestoreSuggestionInput,
    output_schema=RestoreSuggestionOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore,
    hidden=True,
)
