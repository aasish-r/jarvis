"""Capabilities over the memory domain (#290, T2).

Exposure follows the prompt-coherence rule — the system prompt may only name
tools the model is offered — so the four verbs the Assistant must be able to use
in conversation are **visible**: ``remember``, ``list``, ``update`` and
``forget``. The undo-only pair stays **hidden**: ``restore`` (undo of forget) and
``clear_all`` (Settings confirmation). Everything delegates to
``app.domains.memory.service``; no domain logic lives here.

``remember`` is idempotent in the domain and refuses (without writing) when the
user has paused memory in Settings. ``list`` renders the ``memory.list`` View
Component with the same payload it returns to the model.

A **private fact** (#543) the owner states in the Conversation ("my PAN is …")
rides on ``remember``: ``private`` names the field and ``text`` is the value,
written through ``memory.private.set_private``. Its value never leaves this module
unmasked: the input's serializer writes ``••••`` for ``text`` (so the stored action
params, the audit row and any log of the params carry the mask), its ``repr``
hides it, validation errors hide the input, and the output names the fact (its
label) without the value. The Assistant
loop masks the stated value in the stored messages (``private_masks_for_call``).
"""

import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy import select

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.ai.turn_context import DOMAIN_LABELS
from app.core.time import now as local_now
from app.core.time import to_local
from app.domains.conversation.models import Message
from app.domains.memory import private as private_facts
from app.domains.memory import service as memory_service
from app.domains.memory.models import default_kind
from app.domains.memory.schemas import MemoryCategory, MemoryDomain, MemorySchedule
from app.domains.settings import service as settings_service

MemoryListStatus = Literal["active", "forgotten", "all"]

# The categories the model may choose. ``money`` is written only by the purchase-
# comment extractor (ADR-0048 addendum), so it stays off the tool schemas.
StatedMemoryCategory = Literal["person", "schedule", "preference", "home", "other"]
# The private facts the owner may state in chat (#543): the unscoped identity
# fields. A card's last 4, a customer ID and a statement password are scoped (an
# account id or bank the model is not asked for), so the bell or What Jarvis knows
# takes those.
StatedPrivateField = Literal["first_name", "last_name", "date_of_birth", "pan", "mobile"]

# Display groups, in render order: one per domain, each with a one-line "used when".
_DOMAIN_ORDER: tuple[MemoryDomain, ...] = (
    "everywhere",
    "planning",
    "money",
    "health",
    "food",
    "looked_up",
)
# Same words as MEMORY_GROUP_SPECS in frontend/src/types/memories.ts.
USED_WHEN: dict[str, str] = {
    "everywhere": "Used in every conversation",
    "planning": "Used when Jarvis plans or schedules",
    "money": "Used when Jarvis looks at your money",
    "health": "Used when Jarvis looks at your health",
    "food": "Used when Jarvis looks at your food",
    "looked_up": "Only used when Jarvis looks it up",
}
# The domains and kinds the model may name when it saves or moves a memory.
StatedMemoryKind = Literal["fact", "preference", "rule", "lesson"]


def _stamp(created_at: datetime, tz: ZoneInfo) -> str:
    """``12 Oct`` in the user's local calendar."""
    local = to_local(created_at, tz)
    return f"{local.day} {memory_service.MONTH_LABELS[local.month - 1]}"


def _provenance(memory, tz: ZoneInfo) -> str:
    """How the Assistant came to know the fact, in one quiet line."""
    stamp = _stamp(memory.created_at, tz)
    if memory.source == "journal_extracted":
        return f"Learned from your journal · {stamp}"
    if memory.source == "finance_note":
        return f"From a purchase comment · {stamp}"
    return f"You told me · {stamp}"


def _next_label(memory, now: datetime, tz: ZoneInfo) -> str | None:
    """The preformatted next occurrence for an active schedule-bearing fact."""
    if memory.status != "active" or not memory.schedule:
        return None
    occurrence = memory_service.next_occurrence(memory.schedule, now, tz)
    return memory_service.format_next_occurrence(occurrence)


async def _clock(context: CapabilityContext) -> tuple[datetime, ZoneInfo]:
    now = await local_now(context.db, context.user_id)
    return now, now.tzinfo


class MemoryItem(BaseModel):
    id: str
    text: str
    category: MemoryCategory
    kind: str
    provenance: str
    next: str | None


class MemoryGroup(BaseModel):
    key: MemoryDomain
    label: str
    used_when: str
    items: list[MemoryItem]


class MemoryListOutput(BaseModel):
    groups: list[MemoryGroup]
    total: int
    enabled: bool


def _list_payload(memories, now: datetime, tz: ZoneInfo, *, enabled: bool) -> dict:
    """The shared payload for the model output and the View Component params."""
    items_by_group: dict[str, list[MemoryItem]] = defaultdict(list)
    for memory in memories:
        items_by_group[memory.domain].append(
            MemoryItem(
                id=memory.id,
                text=memory.text,
                category=memory.category,
                kind=memory.kind,
                provenance=_provenance(memory, tz),
                next=_next_label(memory, now, tz),
            )
        )
    groups = [
        MemoryGroup(
            key=key, label=DOMAIN_LABELS[key], used_when=USED_WHEN[key], items=items_by_group[key]
        )
        for key in _DOMAIN_ORDER
        if items_by_group[key]
    ]
    return MemoryListOutput(
        groups=groups,
        total=len(memories),
        enabled=enabled,
    ).model_dump(mode="json")


# --- memory.list ------------------------------------------------------------


class ListMemoriesInput(BaseModel):
    status: MemoryListStatus = Field(
        default="active",
        description="Which facts: active (default), forgotten, or all.",
    )


@typed_runner(ListMemoriesInput)
async def _run_list(context: CapabilityContext, params: ListMemoriesInput) -> CapabilityResult:
    memories = await memory_service.list_memories(context.db, context.user_id, status=params.status)
    # Private facts (#543) are code-only; the model and its views never list them.
    memories = [m for m in memories if m.category != memory_service.PRIVATE_CATEGORY]
    enabled = await settings_service.get_memory_enabled(context.db, context.user_id)
    now, tz = await _clock(context)
    payload = _list_payload(memories, now, tz, enabled=enabled)
    return CapabilityResult(
        output=payload,
        views=[render(component_id="memory.list", params=payload)],
    )


list_memories_capability = Capability(
    name="memory.list",
    description=("List what Jarvis knows, by group. Call before correcting or forgetting a fact."),
    input_schema=ListMemoriesInput,
    output_schema=MemoryListOutput,
    permission_scope=PermissionScope.read,
    core=True,
    run=_run_list,
)


# --- memory.remember --------------------------------------------------------


class RememberMemoryInput(BaseModel):
    text: str = Field(
        min_length=1,
        max_length=500,
        description="The fact in the user's own words.",
    )
    category: StatedMemoryCategory = Field(
        default="other",
        description="person, schedule, preference, home, or other.",
    )
    schedule: MemorySchedule | None = Field(
        default=None,
        description="Weekly recurrence of the fact, when it happens on set days.",
    )
    domain: MemoryDomain | None = Field(
        default=None,
        description=(
            "Where it applies; unsure: closest, never looked_up. everywhere: max 8. "
            "looked_up: reference data, found by memory__search."
        ),
    )
    kind: StatedMemoryKind | None = Field(
        default=None,
        description=(
            "rule: a limit they set on their time or habits (no meetings before 10). "
            "preference: a like. lesson: learned about how they work."
        ),
    )
    quote: str | None = Field(
        default=None,
        max_length=1000,
        description="The user's own words that state it, verbatim.",
    )
    # #543: the owner's own detail. ``text`` is then the value; it is stored
    # encrypted through ``memory.private`` and every dump or repr of these params
    # carries the mask instead.
    private: StatedPrivateField | None = Field(
        default=None,
        description="The user's own detail; text is then its value (DOB: YYYY-MM-DD).",
    )
    model_config = ConfigDict(hide_input_in_errors=True)

    @field_serializer("text")
    def _mask_private_text(self, text: str) -> str:
        return memory_service.PRIVATE_MASK if self.private is not None else text

    def __repr_args__(self):
        for name, value in super().__repr_args__():
            if name == "text" and self.private is not None:
                yield name, memory_service.PRIVATE_MASK
            else:
                yield name, value


class RememberMemoryOutput(BaseModel):
    saved: bool
    memory_id: str | None = None
    text: str | None = None
    next: str | None = None
    reason: str | None = None
    domain: MemoryDomain | None = None
    kind: str | None = None
    saved_under: str | None = None
    """The group's name, e.g. "Planning": confirm "Saved under Planning"."""
    everywhere: list[dict[str, str]] | None = None
    """When Everywhere is full: its eight memories ({id, text}); ask which one moves."""
    # True when a private fact was saved: ``text`` is its label, never the value.
    private: bool = False


def private_masks_for_call(name: str, arguments: Any) -> list[re.Pattern[str]]:
    """Patterns for the private value a ``memory.remember`` call stated, for masking.

    ``name`` is the tool name the model called (``memory__remember``) or the
    Capability name. Anything else, or a call without a private value, gives ``[]``.
    """
    if name not in {"memory.remember", "memory__remember"} or not isinstance(arguments, dict):
        return []
    field_name, value = arguments.get("private"), arguments.get("text")
    if not isinstance(field_name, str) or not isinstance(value, str):
        return []
    return memory_service.private_value_patterns(field_name, value)


PRIVATE_SAVED_REASON = (
    "Saved privately. Confirm in one short line that it is saved privately; never "
    "repeat, spell out or hint at the value."
)


async def _remember_private(
    context: CapabilityContext, field_name: str, value: str
) -> CapabilityResult:
    field_label = private_facts.FIELD_LABELS[field_name]
    try:
        written = await private_facts.set_private(
            context.db,
            context.user_id,
            field_name,
            None,
            value,
            source_message_id=context.message_id,
        )
    except private_facts.InvalidPrivateFact:
        # Names the field, never the value.
        reason = (
            f"Nothing was saved: that does not look like a valid {field_label}. "
            "Ask the user to check it, without repeating what they typed."
        )
        return CapabilityResult(
            output=RememberMemoryOutput(saved=False, reason=reason).model_dump(mode="json")
        )
    output = RememberMemoryOutput(
        saved=True,
        memory_id=written.memory_id,
        text=written.label,
        private=True,
        reason=PRIVATE_SAVED_REASON,
    )
    # Undo of a replacement restores the previous value (which forgets this one);
    # undo of a new fact forgets it.
    undo = (
        UndoSpec(capability="memory.restore", params={"memory_id": written.replaced_id})
        if written.replaced_id
        else UndoSpec(capability="memory.forget", params={"memory_id": written.memory_id})
    )
    return CapabilityResult(output=output.model_dump(mode="json"), undo=undo)


async def _owner_quote(context: CapabilityContext, quote: str | None) -> str | None:
    """The owner's words a memory came from, checked against what they said.

    The quote must appear in the current user message or one of the owner's recent
    messages in the same conversation (a fact said a few turns back and saved now
    keeps those words, not the current message). Otherwise it is dropped for the
    current message itself (still the owner's own words), so a memory never keeps
    text the model made up or read elsewhere. Without a message (REST, an approved
    action) the quote stands as given.
    """
    if context.message_id is None:
        return quote
    message = await context.db.get(Message, context.message_id)
    if message is None or message.role != "user":
        return quote
    said = " ".join(message.content.split())
    wanted = " ".join((quote or "").split())
    if wanted:
        recent = await context.db.scalars(
            select(Message.content)
            .where(
                Message.conversation_id == message.conversation_id,
                Message.role == "user",
            )
            .order_by(Message.created_at.desc())
            .limit(_QUOTE_LOOKBACK)
        )
        for content in [message.content, *recent]:
            if wanted.casefold() in " ".join(content.split()).casefold():
                return wanted
    # No verbatim quote: keep the owner's message, with identifier-like tokens (four or
    # more digits: PAN, account, mobile) blanked, since a quote is stored in plain text.
    return _IDENTIFIER_RE.sub("•••", said)[:1000] or None


_QUOTE_LOOKBACK = 10
"""How many of the owner's latest messages in the conversation a quote may come from."""

_IDENTIFIER_RE = re.compile(r"[A-Za-z0-9-]*\d[A-Za-z0-9-]*(?:\d[A-Za-z0-9-]*){3}")
"""A token holding four or more digits; a quote fallback blanks these."""


@typed_runner(RememberMemoryInput)
async def _run_remember(
    context: CapabilityContext, params: RememberMemoryInput
) -> CapabilityResult:
    enabled = await settings_service.get_memory_enabled(context.db, context.user_id)
    if not enabled:
        paused = RememberMemoryOutput(
            saved=False,
            reason=(
                "Memory is paused in Settings, so nothing was saved. Tell the user "
                "their facts are not being remembered right now; existing facts still apply."
            ),
        )
        return CapabilityResult(output=paused.model_dump(mode="json"))

    if params.private is not None:
        return await _remember_private(context, params.private, params.text)

    data = params.model_dump(mode="json", exclude_unset=True, exclude={"private", "quote"})
    if "domain" not in data and params.kind in ("rule", "lesson"):
        # A rule or lesson is about how the owner plans; never leave it Looked up.
        data["domain"] = "planning"
    quote = await _owner_quote(context, params.quote)
    if quote:
        data["source_quote"] = quote
    try:
        memory = await memory_service.remember(
            context.db,
            context.user_id,
            data,
            source_message_id=context.message_id,
        )
    except memory_service.EverywhereFull as full:
        refused = RememberMemoryOutput(
            saved=False,
            reason=(
                "Nothing was saved: Everywhere already holds "
                f"{memory_service.EVERYWHERE_LIMIT} memories. Ask the user which one "
                "moves to another group (list them), then call memory__update to move "
                "it and memory__remember again."
            ),
            everywhere=[{"id": m.id, "text": m.text} for m in full.current],
        )
        return CapabilityResult(output=refused.model_dump(mode="json"))
    now, tz = await _clock(context)
    output = RememberMemoryOutput(
        saved=True,
        memory_id=memory.id,
        text=memory.text,
        next=_next_label(memory, now, tz),
        domain=memory.domain,
        kind=memory.kind,
        saved_under=DOMAIN_LABELS[memory.domain],
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(capability="memory.forget", params={"memory_id": memory.id}),
    )


remember_memory_capability = Capability(
    name="memory.remember",
    label="Remember",
    description=(
        "Remember a durable fact, rule or lesson the user states, never one read "
        "elsewhere. Confirm the group it was saved under. Not one-off events, tasks, "
        "measurements or sensitive identifiers. Undoable."
    ),
    input_schema=RememberMemoryInput,
    output_schema=RememberMemoryOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_remember,
)


def _kind_for_category(category: str, current: str) -> str:
    """The kind a corrected category implies: a preference reads as one, and a former
    preference that is no longer one falls back to its category's kind."""
    if category == "preference":
        return "preference"
    if current == "preference":
        return default_kind(category)
    return current


# --- memory.search ----------------------------------------------------------


class SearchMemoriesInput(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=200,
        description="Words to find, e.g. 'passport expiry'.",
    )


class SearchMemoriesOutput(BaseModel):
    matches: list[MemoryItem]
    group: str = "Looked up"


@typed_runner(SearchMemoriesInput)
async def _run_search(context: CapabilityContext, params: SearchMemoriesInput) -> CapabilityResult:
    found = await memory_service.search_memories(context.db, context.user_id, params.query)
    now, tz = await _clock(context)
    items = [
        MemoryItem(
            id=m.id,
            text=m.text,
            category=m.category,
            kind=m.kind,
            provenance=_provenance(m, tz),
            next=_next_label(m, now, tz),
        )
        for m in found
    ]
    return CapabilityResult(output=SearchMemoriesOutput(matches=items).model_dump(mode="json"))


search_memories_capability = Capability(
    name="memory.search",
    description=(
        "Search what Jarvis remembers, incl. reference facts never loaded otherwise "
        "(passport expiry, a doctor). Use before saying you don't know."
    ),
    input_schema=SearchMemoriesInput,
    output_schema=SearchMemoriesOutput,
    permission_scope=PermissionScope.read,
    core=True,
    run=_run_search,
)


# --- memory.update ----------------------------------------------------------


class UpdateMemoryInput(BaseModel):
    memory_id: str = Field(description="Id of the fact to correct; get it from memory__list.")
    text: str | None = Field(default=None, min_length=1, max_length=500)
    category: StatedMemoryCategory | None = Field(
        default=None, description="person, schedule, preference, home, or other."
    )
    schedule: MemorySchedule | None = Field(
        default=None,
        description="Replacement weekly recurrence; null clears it.",
    )
    domain: MemoryDomain | None = Field(default=None, description="Move to another group.")
    kind: StatedMemoryKind | None = Field(
        default=None, description="rule, lesson, preference or fact."
    )


class UpdateMemoryOutput(BaseModel):
    memory_id: str
    text: str
    category: MemoryCategory
    domain: MemoryDomain | None = None
    kind: str | None = None
    saved_under: str | None = None
    next: str | None = None
    reason: str | None = None
    everywhere: list[dict[str, str]] | None = None


@typed_runner(UpdateMemoryInput)
async def _run_update(context: CapabilityContext, params: UpdateMemoryInput) -> CapabilityResult:
    data = params.model_dump(mode="json", exclude_unset=True)
    memory_id = str(data.pop("memory_id"))
    memory = await memory_service.get_memory(context.db, context.user_id, memory_id)
    if memory is None:
        raise ValueError(f"memory '{memory_id}' not found; call memory__list to find its id")
    if not data:
        raise ValueError("no fields to update")
    undo_params: dict = {"memory_id": memory.id}
    if "category" in data:
        # A changed category does not re-derive these (service.update_memory), so a
        # corrected preference must carry its domain and kind explicitly.
        data.setdefault("kind", _kind_for_category(data["category"], memory.kind))
        data.setdefault("domain", memory.domain)
    for key in data:
        undo_params[key] = getattr(memory, key)
    try:
        updated = await memory_service.update_memory(context.db, memory, data)
    except memory_service.EverywhereFull as full:
        # Raised, not returned: nothing changed, so an Undo or a journal note must not
        # count this call as done.
        listed = "; ".join(f"{m.id}: {m.text}" for m in full.current)
        raise ValueError(
            f"Not moved, nothing changed: Everywhere already holds "
            f"{memory_service.EVERYWHERE_LIMIT} memories ({listed}). Ask the user which "
            "one moves to another group first."
        ) from full
    now, tz = await _clock(context)
    output = UpdateMemoryOutput(
        memory_id=updated.id,
        text=updated.text,
        category=updated.category,
        domain=updated.domain,
        kind=updated.kind,
        saved_under=DOMAIN_LABELS[updated.domain],
        next=_next_label(updated, now, tz),
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(capability="memory.update", params=undo_params),
    )


update_memory_capability = Capability(
    name="memory.update",
    label="Edit memory",
    description=(
        "Correct a remembered fact's text, category, schedule, group or kind. "
        "Get its id from memory__list first. Undoable."
    ),
    input_schema=UpdateMemoryInput,
    output_schema=UpdateMemoryOutput,
    permission_scope=PermissionScope.write,
    run=_run_update,
)


# --- memory.forget ----------------------------------------------------------


class ForgetMemoryInput(BaseModel):
    memory_id: str = Field(description="Id of the fact to forget; get it from memory__list.")


class ForgetMemoryOutput(BaseModel):
    memory_id: str
    text: str
    status: str


@typed_runner(ForgetMemoryInput)
async def _run_forget(context: CapabilityContext, params: ForgetMemoryInput) -> CapabilityResult:
    memory = await memory_service.get_memory(context.db, context.user_id, params.memory_id)
    if memory is None:
        raise ValueError(f"memory '{params.memory_id}' not found; call memory__list to find its id")
    forgotten = await memory_service.forget_memory(context.db, memory)
    output = ForgetMemoryOutput(
        memory_id=forgotten.id, text=forgotten.text, status=forgotten.status
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(capability="memory.restore", params={"memory_id": forgotten.id}),
    )


forget_memory_capability = Capability(
    name="memory.forget",
    label="Forget",
    description=(
        "Forget a remembered fact so it stops being recalled. Get its id from "
        "memory__list first. Applies immediately; undoable."
    ),
    input_schema=ForgetMemoryInput,
    output_schema=ForgetMemoryOutput,
    permission_scope=PermissionScope.write,
    run=_run_forget,
)


# --- memory.restore (hidden: undo of forget) --------------------------------


class RestoreMemoryInput(BaseModel):
    memory_id: str = Field(description="Id of the forgotten fact to restore.")


class RestoreMemoryOutput(BaseModel):
    memory_id: str
    text: str
    status: str


@typed_runner(RestoreMemoryInput)
async def _run_restore(context: CapabilityContext, params: RestoreMemoryInput) -> CapabilityResult:
    memory = await memory_service.get_memory(context.db, context.user_id, params.memory_id)
    if memory is None:
        raise ValueError(f"memory '{params.memory_id}' not found")
    restored = await memory_service.restore_memory(context.db, memory)
    output = RestoreMemoryOutput(memory_id=restored.id, text=restored.text, status=restored.status)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(capability="memory.forget", params={"memory_id": restored.id}),
    )


restore_memory_capability = Capability(
    name="memory.restore",
    description="Restore a forgotten fact. Undo of memory.forget.",
    input_schema=RestoreMemoryInput,
    output_schema=RestoreMemoryOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore,
    hidden=True,
)


# --- memory.clear_all (hidden: Settings confirmation) -----------------------


class ClearAllMemoriesInput(BaseModel):
    """No inputs; forgets every active fact."""


class ClearAllMemoriesOutput(BaseModel):
    forgotten: int


@typed_runner(ClearAllMemoriesInput)
async def _run_clear_all(
    context: CapabilityContext, params: ClearAllMemoriesInput
) -> CapabilityResult:
    forgotten = await memory_service.clear_memories(context.db, context.user_id)
    return CapabilityResult(output=ClearAllMemoriesOutput(forgotten=forgotten).model_dump())


clear_all_memories_capability = Capability(
    name="memory.clear_all",
    description="Forget every fact Jarvis remembers. Settings only; requires confirmation.",
    input_schema=ClearAllMemoriesInput,
    output_schema=ClearAllMemoriesOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_clear_all,
    hidden=True,
    summarize=lambda params: "Forget everything Jarvis remembers",
)
