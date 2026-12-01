"""The journal reader: the Assistant reads an entry's new lines (#549, ADR-0059).

``read_entry`` is the one way a journal entry changes records. T3's journal
service calls it from the debounced read job, the nightly sweep and the backlog;
tests outside this module mock it at this interface.

How one read runs:

- **One silent Assistant turn per call**, in the entry's hidden journal thread
  (``Conversation`` with ``status="journal"`` and ``journal_day=entry.date``;
  created on first read). The turn is ``assistant.run_loop``: the same
  Capabilities, discovery and trust spine as ``assistant.stream_turn``, with a
  journal system prompt and four journal tools. A write applies at once and
  records an ``AssistantAction``; a destructive Capability is staged as a
  ``PendingAction``. Nothing is appended to, or read from, the user's active
  Conversation (AC12): the thread holds one user message (the read) and one
  assistant message (the model's private summary) per read, as audit trail.
- **Inputs.** The full entry text is context; ``targets`` (from
  ``journal.diff.compute_extraction_targets``) are the only lines the turn may
  act on. "Jarvis asked" lines (``journal.asked_lines``) are Jarvis's own
  questions, never targets. The entry's notes and the day's ``pending`` prompts
  are context too, so later writing can settle, correct or answer them. Each
  read is a fresh model context: the thread's earlier messages are not replayed.
- **Every write names its line.** Each non-read tool the model is offered gains
  two journal arguments, ``journal_source_line`` (required) and
  ``journal_label``, plus ``journal_corrects_note_id`` for a correction. The
  reader strips them before the Capability validates its own params, checks the
  line is one of this read's target lines (a fragment of exactly one target line
  snaps to the whole line), and writes the note: ``done`` with the action for an
  applied write, ``needs_ok`` with ``pending_action_id`` for a staged one.
- **Journal tools** (loop-level, like ``assistant__search_tools``; never in the
  registry, never through the trust spine themselves):
  ``journal__ask_owner`` writes a ``needs_ok`` note with one-tap choices (a
  "Leave it" choice is always added); ``journal__settle_note`` runs one choice
  of an open note because later writing answered it (AC7);
  ``journal__add_prompt`` adds a ``journal``-source prompt (AC10);
  ``journal__retire_prompt`` retires a pending prompt the writing answered.
- **The journal rule.** Act only on what the lines state as done or decided.
  Wishes and venting change nothing and leave no note (AC5). ``journal.append``
  and the bell's ``suggestions.*`` writes are refused: a read never writes the
  entry it reads and never stages a bell ``Suggestion`` (AC16).
- **Later reads.** An edited line arrives as a target; the model corrects the
  ``done`` note's record with an update call that names the note (AC11) and the
  note is rewritten in place. The note keeps its original action, so Undo
  reverses what the note first did (a corrected new task is removed, not moved
  back). Deleting a line undoes nothing: the reader never moves a note to
  ``undone``.
- **Past days.** ``past_day=True`` applies nothing: a write becomes a
  ``needs_ok`` note with a "Do it" choice, and settling is refused (AC15).
- **The entry's day rides on every write.** A Capability that declares a
  ``day_param`` (a log whose runner fills a missing day from today) gets the
  entry's date in that field when the model left it out, both for a write that
  runs now and for a choice stored to run when tapped. A "Do it" tapped on
  Tuesday for Monday's run logs Monday.
- **No targets, no call.** An empty ``targets`` list (or only asked lines)
  returns ``JournalReadResult(made_call=False)`` without touching the model.

The caller owns the transaction boundary and the per-entry lock; the reader
flushes but does not commit. A model failure propagates to the caller.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.ai import assistant, trust, turn_context
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import Capability, PermissionScope
from app.ai.llm import ToolCall
from app.core.time import now as local_now
from app.domains.coaching.digest_models import (
    DIGEST_SOURCE_JOURNAL,
    DIGEST_STATUS_PENDING,
    DIGEST_STATUS_RETIRED,
    JOURNAL_PROMPT_KIND,
    JOURNAL_PROMPT_REF_TYPE,
    CoachingDigestItem,
)
from app.domains.conversation.models import Conversation
from app.domains.conversation.service import append_message, get_or_create_journal_thread
from app.domains.journal.asked_lines import ASKED_PREFIX, is_asked_line, owner_lines
from app.domains.journal.models import (
    NOTE_STATE_DECLINED,
    NOTE_STATE_DONE,
    NOTE_STATE_NEEDS_OK,
    NOTE_STATE_RESOLVED,
    JournalNote,
)
from app.domains.journal.schemas import JournalNoteChoice

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.ai.capabilities import CapabilityRegistry
    from app.ai.llm import LLMClient
    from app.core.models import InputSource

logger = logging.getLogger(__name__)

#: Telemetry purpose of a journal read's model steps.
PURPOSE_JOURNAL_READ = "journal_read"

#: Open journal-source prompts a day may hold; more would crowd the page.
MAX_JOURNAL_PROMPTS = 3

#: Capabilities a journal read may never call: it never writes the entry it is
#: reading, and the bell is not a journal surface (ADR-0059 §3).
_REFUSED_PREFIXES = ("journal.append", "suggestions.")

SOURCE_LINE_ARG = "journal_source_line"
LABEL_ARG = "journal_label"
CORRECTS_ARG = "journal_corrects_note_id"
_JOURNAL_ARGS = (SOURCE_LINE_ARG, LABEL_ARG, CORRECTS_ARG)

LEAVE_IT_CHOICE = {"id": "leave", "label": "Leave it", "capability": None, "params": {}}
DO_IT_CHOICE_ID = "do"

ASK_OWNER_TOOL = "journal__ask_owner"
SETTLE_NOTE_TOOL = "journal__settle_note"
ADD_PROMPT_TOOL = "journal__add_prompt"
RETIRE_PROMPT_TOOL = "journal__retire_prompt"

JOURNAL_READ_PROMPT = (
    "\n\nTHIS TURN IS A SILENT JOURNAL READ, NOT A CONVERSATION. The user is writing "
    "their journal; nobody reads your reply, so never ask the user anything in "
    "prose and keep your final answer to one short private line. These rules "
    "override any conversational instruction above. Act only on what the TARGET "
    "LINES state as done or decided ('ran 5k before lunch', 'let the passport go', "
    "'moved the dentist to Friday'): call the tool the Conversation would use, "
    "right away, without asking. A wish, a worry, venting, self-talk or a vague "
    "aspiration ('I wish I could skip Monday', 'I should quit the gym, ugh') "
    "changes nothing: call no write tool and add no note. The test is not a "
    "keyword such as 'should'; it is whether the line names a concrete action "
    "the owner means to take: an object, a person or a time ('Should call Mum "
    "this weekend', 'need to book the dentist', 'must renew the passport before "
    "March'). Such a line is an INTENTION: a plan, not something done, so never "
    "apply it silently. If a detail is missing (when? which?), call "
    "journal__ask_owner with one-tap choices, such as the day plus 'Leave it'. "
    "If nothing is missing, still ask once to confirm ('Add Call Mum for "
    "Sunday?'). Never act on a line that is only context. Every write tool takes "
    "journal_source_line: copy the exact target line that caused it, and give "
    "journal_label as a short margin note ('Logged a 5k run'). Lines starting "
    "'Jarvis asked:' are your own earlier questions, "
    "never the user's words; the lines beneath one are the user's answer. When "
    "new writing settles an OPEN NOTE, call journal__settle_note with the choice "
    "it picks and source_line, the target line that answers it. When a target "
    "line is an edited version of a DONE NOTE's line "
    "('Friday' became 'Saturday', or the line that settled it was edited), "
    "correct that record with the matching update "
    "tool and pass journal_corrects_note_id. A line that disappeared undoes "
    "nothing. When the writing already answers an OPEN PROMPT, call "
    "journal__retire_prompt. When a target line opens a thread worth reflecting "
    "on, call journal__add_prompt with one short question that names its subject. "
    "Never stage a bell suggestion."
)

PAST_DAY_PROMPT = (
    " This entry is for a past day: nothing you call applies now. Every write you "
    "call becomes a 'needs your OK' note the user taps later, so still call the "
    "write you would make. Read relative dates ('yesterday', 'Friday') from the "
    "entry's own date, not today's."
)


def _object_schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required}


_CHOICE_SCHEMA = _object_schema(
    {
        "id": {"type": "string", "description": "Short stable id, e.g. 'sat'."},
        "label": {"type": "string", "description": "The tap text, at most 80 chars."},
        "tool": {
            "type": ["string", "null"],
            "description": "The write tool this choice runs, or null for 'leave it'.",
        },
        "arguments": {"type": "object", "description": "That tool's arguments."},
    },
    ["id", "label"],
)

JOURNAL_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": ASK_OWNER_TOOL,
            "description": (
                "Put a 'needs your OK' note beside a target line whose change is "
                "unclear, with one-tap choices. Nothing applies until the user taps."
            ),
            "parameters": _object_schema(
                {
                    "source_line": {"type": "string", "description": "The exact target line."},
                    "label": {"type": "string", "description": "The note, e.g. 'Call Mum: when?'"},
                    "choices": {"type": "array", "items": _CHOICE_SCHEMA, "minItems": 1},
                },
                ["source_line", "label", "choices"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": SETTLE_NOTE_TOOL,
            "description": (
                "Run one choice of an OPEN NOTE because the user's new writing "
                "answers it. arguments may add details the writing gave."
            ),
            "parameters": _object_schema(
                {
                    "note_id": {"type": "string"},
                    "choice_id": {"type": "string"},
                    "source_line": {
                        "type": "string",
                        "description": "The exact target line whose writing settles the note.",
                    },
                    "arguments": {"type": "object"},
                },
                ["note_id", "choice_id"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": ADD_PROMPT_TOOL,
            "description": (
                "Add a reflective question to the prompts below the entry. One "
                "short question that names its subject."
            ),
            "parameters": _object_schema({"question": {"type": "string"}}, ["question"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": RETIRE_PROMPT_TOOL,
            "description": "Retire an OPEN PROMPT the user's writing already answers.",
            "parameters": _object_schema({"prompt_id": {"type": "string"}}, ["prompt_id"]),
        },
    },
]


class _ChoiceArgs(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class _AskOwnerArgs(BaseModel):
    source_line: str
    label: str = Field(min_length=1)
    choices: list[_ChoiceArgs] = Field(min_length=1)


class _SettleArgs(BaseModel):
    note_id: str
    choice_id: str
    source_line: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class _AddPromptArgs(BaseModel):
    question: str = Field(min_length=1)


class _RetirePromptArgs(BaseModel):
    prompt_id: str


@dataclass(frozen=True)
class JournalReadResult:
    """What one read changed, by id. The journal service logs it; tests assert it.

    Every list holds row ids written or moved by *this* read only:

    - ``conversation_id``: the hidden journal thread the turn ran in (``None``
      when no call was made).
    - ``made_call``: whether the model was called at all.
    - ``applied_action_ids``: ``AssistantAction`` ids applied (new or settling).
    - ``staged_pending_action_ids``: ``PendingAction`` ids the trust spine staged.
    - ``notes_created``: new ``JournalNote`` ids (``done`` or ``needs_ok``).
    - ``notes_settled``: ``needs_ok`` notes this read moved to ``done`` /
      ``resolved`` / ``declined`` from the owner's later writing (AC7).
    - ``notes_corrected``: ``done`` notes whose action was corrected after the
      source line was edited (AC11).
    - ``prompts_added``: new ``journal``-source ``coaching_digest_items`` ids.
    - ``prompts_retired``: prompt ids moved to ``retired`` because the writing
      answered them (AC10).
    """

    made_call: bool = False
    conversation_id: str | None = None
    applied_action_ids: list[str] = field(default_factory=list)
    staged_pending_action_ids: list[str] = field(default_factory=list)
    notes_created: list[str] = field(default_factory=list)
    notes_settled: list[str] = field(default_factory=list)
    notes_corrected: list[str] = field(default_factory=list)
    prompts_added: list[str] = field(default_factory=list)
    prompts_retired: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """True when the read wrote or moved anything the page shows."""
        return any(
            (
                self.applied_action_ids,
                self.staged_pending_action_ids,
                self.notes_created,
                self.notes_settled,
                self.notes_corrected,
                self.prompts_added,
                self.prompts_retired,
            )
        )


# --- the hidden thread --------------------------------------------------------


async def journal_thread(db: AsyncSession, user_id: str, day: date) -> Conversation:
    """The day's hidden journal thread, created on first read. Never ``active``."""
    return await get_or_create_journal_thread(db, user_id, day)


# --- target lines ---------------------------------------------------------------


def _target_lines(targets: list[str]) -> list[str]:
    """Every owner line inside the target segments, stripped, asked lines removed."""
    lines: list[str] = []
    for segment in targets:
        for line in segment.splitlines():
            stripped = line.strip()
            if stripped and not is_asked_line(stripped) and stripped not in lines:
                lines.append(stripped)
    return lines


def _resolve_line(candidate: str, lines: list[str]) -> str | None:
    """The target line ``candidate`` names: exact, or the one line it is part of."""
    wanted = " ".join(candidate.split())
    if not wanted:
        return None
    for line in lines:
        if " ".join(line.split()) == wanted:
            return line
    containing = [line for line in lines if wanted.lower() in line.lower()]
    return containing[0] if len(containing) == 1 else None


def _prompt_key(question: str) -> str:
    folded = " ".join(question.lower().split())
    return hashlib.sha256(folded.encode()).hexdigest()[:16]


# Output ids that link to something else, never the record a write produced.
_LINK_IDS = ("goal_id", "series_id", "list_id", "conversation_id", "message_id")


def _ref_from_output(capability: Capability, output: Any) -> tuple[str | None, str | None]:
    """The record a write produced: ``task_id`` first, else its first own ``*_id``.

    A ``log_id`` is named for the Capability's namespace (``fitness``), since a
    bare "log" says nothing about what the margin note is about.
    """
    if not isinstance(output, dict):
        return None, None
    task_id = output.get("task_id")
    if isinstance(task_id, str) and task_id:
        return "task", task_id
    for key, value in output.items():
        if key in _LINK_IDS or not key.endswith("_id"):
            continue
        if isinstance(value, str) and value:
            ref_type = capability.name.split(".")[0] if key == "log_id" else key[: -len("_id")]
            return ref_type, value
    return None, None


def _label(text: str) -> str:
    folded = " ".join(text.split())
    return folded if len(folded) <= 300 else folded[:299].rstrip() + "…"


def _summary(capability: Capability, arguments: dict) -> str:
    """The trust spine's one-line summary of a call, for a note with no label."""
    try:
        return trust.summarize(capability, capability.input_schema.model_validate(arguments))
    except ValidationError:
        return capability.name.replace(".", " ").capitalize()


def _with_journal_args(definitions: list[dict], registry: CapabilityRegistry) -> list[dict]:
    """Add the journal arguments to every write tool the model is offered."""
    shaped: list[dict] = []
    for definition in definitions:
        function = definition.get("function") or {}
        capability = registry.resolve_tool(function.get("name", ""))
        if capability is None or capability.permission_scope is PermissionScope.read:
            shaped.append(definition)
            continue
        definition = copy.deepcopy(definition)
        parameters = definition["function"].setdefault("parameters", {"type": "object"})
        properties = parameters.setdefault("properties", {})
        properties[SOURCE_LINE_ARG] = {
            "type": "string",
            "description": "The exact journal target line this write comes from.",
        }
        properties[LABEL_ARG] = {
            "type": "string",
            "description": "A short margin note for the write, e.g. 'Logged a 5k run'.",
        }
        properties[CORRECTS_ARG] = {
            "type": "string",
            "description": "Only when correcting a DONE NOTE whose line was edited: its id.",
        }
        parameters["required"] = [*parameters.get("required", []), SOURCE_LINE_ARG]
        shaped.append(definition)
    return shaped


# --- the read ---------------------------------------------------------------------


@dataclass
class _Read:
    """One read's state: the entry, what it may touch, and what it changed."""

    db: AsyncSession
    user_id: str
    entry: InputSource
    registry: CapabilityRegistry
    thread_id: str
    message_id: str
    past_day: bool
    lines: list[str]
    notes: dict[str, JournalNote]
    prompts: dict[str, CoachingDigestItem]
    applied: list[str] = field(default_factory=list)
    actions: list = field(default_factory=list)
    staged: list[str] = field(default_factory=list)
    created: list[str] = field(default_factory=list)
    settled: list[str] = field(default_factory=list)
    corrected: list[str] = field(default_factory=list)
    prompts_added: list[str] = field(default_factory=list)
    prompts_retired: list[str] = field(default_factory=list)

    def result(self) -> JournalReadResult:
        return JournalReadResult(
            made_call=True,
            conversation_id=self.thread_id,
            applied_action_ids=self.applied,
            staged_pending_action_ids=self.staged,
            notes_created=self.created,
            notes_settled=self.settled,
            notes_corrected=self.corrected,
            prompts_added=self.prompts_added,
            prompts_retired=self.prompts_retired,
        )

    # -- routing ----------------------------------------------------------------

    async def handle(self, call: ToolCall) -> dict | None:
        handlers = {
            ASK_OWNER_TOOL: self._ask_owner,
            SETTLE_NOTE_TOOL: self._settle_note,
            ADD_PROMPT_TOOL: self._add_prompt,
            RETIRE_PROMPT_TOOL: self._retire_prompt,
        }
        handler = handlers.get(call.name)
        if handler is not None:
            try:
                return await handler(call.arguments or {})
            except ValidationError as exc:
                return {"error": f"Invalid arguments: {exc.errors()[0].get('msg')}"}
        capability = self.registry.resolve_tool(call.name)
        if capability is None or capability.hidden:
            return None  # the loop reports the unknown tool
        if capability.permission_scope is PermissionScope.read:
            # A read runs freely; the journal arguments are only on writes.
            call.arguments = _strip_journal_args(call.arguments)
            return None
        return await self._write(call, capability)

    def _refused(self, capability: Capability) -> bool:
        return capability.name.startswith(_REFUSED_PREFIXES)

    def _validate(self, capability: Capability, arguments: dict) -> dict:
        """The params a choice stores: validated now, so the tap cannot fail on shape.

        Dumped by alias, so a field the schema reads by alias (``tasks.log_quota``
        ``date``) round-trips when the tap validates it again.
        """
        params = capability.input_schema.model_validate(self._with_day(capability, arguments))
        return params.model_dump(mode="json", exclude_unset=True, by_alias=True)

    def _with_day(self, capability: Capability, arguments: dict) -> dict:
        """``arguments`` with the entry's date in the Capability's ``day_param``.

        Only when the model left the day out: a day it gave is kept.
        """
        if capability.day_param is None:
            return arguments
        field_info = capability.input_schema.model_fields.get(capability.day_param)
        if field_info is None:
            return arguments
        key = field_info.alias or capability.day_param
        if arguments.get(key) is not None or arguments.get(capability.day_param) is not None:
            return arguments
        return {**arguments, key: self.entry.date.isoformat()}

    # -- writes -------------------------------------------------------------------

    async def _write(self, call: ToolCall, capability: Capability) -> dict:
        arguments = dict(call.arguments or {})
        source = arguments.pop(SOURCE_LINE_ARG, None)
        label = arguments.pop(LABEL_ARG, None)
        corrects = arguments.pop(CORRECTS_ARG, None)
        if self._refused(capability):
            return {"error": f"{call.name} is not available while reading the journal."}
        line = _resolve_line(source, self.lines) if isinstance(source, str) else None
        if line is None:
            return {
                "error": (
                    "journal_source_line must be one of the target lines, copied exactly. "
                    f"Target lines: {json.dumps(self.lines)}"
                )
            }
        arguments = self._with_day(capability, arguments)
        call = ToolCall(id=call.id, name=call.name, arguments=arguments)
        label = _label(label) if isinstance(label, str) and label.strip() else None

        if self.past_day:
            try:
                params = self._validate(capability, arguments)
            except ValidationError as exc:
                return {"error": f"Invalid arguments: {exc.errors()[0].get('msg')}"}
            summary = label or _summary(capability, params)
            note = await self._note(
                line,
                NOTE_STATE_NEEDS_OK,
                summary,
                choices=[
                    {
                        "id": DO_IT_CHOICE_ID,
                        "label": "Do it",
                        "capability": capability.name,
                        "params": params,
                    },
                    dict(LEAVE_IT_CHOICE),
                ],
            )
            return {
                "status": "needs_ok",
                "note_id": note.id,
                "message": "Past day: nothing applied; the user will confirm in the margin.",
            }

        outcome, error = await assistant.execute_capability(
            self.registry, self.db, self.user_id, self.thread_id, call, message_id=self.message_id
        )
        if error is not None:
            return {"error": error}
        if outcome.outcome is trust.TrustOutcome.noop:
            return {"status": "nothing_matched", "message": outcome.message}
        if outcome.outcome is trust.TrustOutcome.staged:
            pending = outcome.pending
            self.staged.append(pending.id)
            note = await self._note(
                line, NOTE_STATE_NEEDS_OK, label or pending.summary, pending_action_id=pending.id
            )
            return {
                "status": "needs_ok",
                "note_id": note.id,
                "pending_action_id": pending.id,
                "summary": pending.summary,
            }

        output = outcome.result.output
        if assistant.result_needs_clarification(outcome.result):
            # The Capability saved nothing; the model may ask with a note.
            return output
        action = outcome.action
        if action is not None:
            self.applied.append(action.id)
            self.actions.append(action)
        ref_type, ref_id = _ref_from_output(capability, output)
        summary = label or (
            output.get("summary") if isinstance(output, dict) and output.get("summary") else None
        )
        summary = _label(summary or _summary(capability, arguments))

        corrected = self.notes.get(corrects) if isinstance(corrects, str) else None
        if corrected is not None and corrected.state == NOTE_STATE_DONE:
            corrected.source_line = line
            corrected.settled_line = None
            corrected.label = summary
            # Keep the note's original action: Undo must reverse what the note
            # did (remove the task it created), not only this correction.
            if corrected.assistant_action_id is None and action is not None:
                corrected.assistant_action_id = action.id
            if ref_id is not None and corrected.ref_id is None:
                corrected.ref_type, corrected.ref_id = ref_type, ref_id
            await self.db.flush()
            if corrected.id not in self.corrected:
                self.corrected.append(corrected.id)
            return {"status": "corrected", "note_id": corrected.id, "result": output}

        note = await self._note(
            line,
            NOTE_STATE_DONE,
            summary,
            ref_type=ref_type,
            ref_id=ref_id,
            assistant_action_id=action.id if action is not None else None,
        )
        return {"status": "done", "note_id": note.id, "result": output}

    async def _note(self, line: str, state: str, label: str, **fields: Any) -> JournalNote:
        note = JournalNote(
            user_id=self.user_id,
            entry_date=self.entry.date,
            input_source_id=self.entry.id,
            source_line=line,
            state=state,
            label=_label(label),
            choices=fields.pop("choices", []),
            **fields,
        )
        self.db.add(note)
        await self.db.flush()
        self.notes[note.id] = note
        self.created.append(note.id)
        return note

    # -- journal tools ------------------------------------------------------------

    async def _ask_owner(self, arguments: dict) -> dict:
        args = _AskOwnerArgs.model_validate(arguments)
        line = _resolve_line(args.source_line, self.lines)
        if line is None:
            return {"error": f"source_line must be one of the target lines: {self.lines}"}
        choices: list[dict] = []
        for choice in args.choices:
            if choice.tool is None:
                choices.append(
                    JournalNoteChoice(id=choice.id, label=choice.label).model_dump(mode="json")
                )
                continue
            capability = self.registry.resolve_tool(choice.tool)
            if (
                capability is None
                or capability.hidden
                or capability.permission_scope is PermissionScope.read
                or self._refused(capability)
            ):
                return {"error": f"Choice '{choice.id}': {choice.tool} is not a write tool."}
            try:
                params = self._validate(capability, _strip_journal_args(choice.arguments))
            except ValidationError as exc:
                return {"error": f"Choice '{choice.id}': {exc.errors()[0].get('msg')}"}
            choices.append(
                JournalNoteChoice(
                    id=choice.id, label=choice.label, capability=capability.name, params=params
                ).model_dump(mode="json")
            )
        if not any(choice["capability"] is None for choice in choices):
            choices.append(dict(LEAVE_IT_CHOICE))
        note = await self._note(line, NOTE_STATE_NEEDS_OK, args.label, choices=choices)
        return {"status": "needs_ok", "note_id": note.id}

    async def _settle_note(self, arguments: dict) -> dict:
        args = _SettleArgs.model_validate(arguments)
        note = self.notes.get(args.note_id)
        if note is None or note.state != NOTE_STATE_NEEDS_OK or not note.choices:
            return {"error": "That is not an open note with choices."}
        if self.past_day:
            return {"error": "Past day: nothing applies; the user taps the note."}
        choice = next((c for c in note.choices if c.get("id") == args.choice_id), None)
        if choice is None:
            return {"error": f"Unknown choice; choices are {[c.get('id') for c in note.choices]}."}
        note.chosen_choice_id = choice["id"]
        note.settled_line = (
            _resolve_line(args.source_line, self.lines) if args.source_line else None
        )
        if note.settled_line is None and self.lines:
            note.settled_line = self.lines[0]
        if choice.get("capability") is None:
            note.state = NOTE_STATE_DECLINED
            await self.db.flush()
            self.settled.append(note.id)
            return {"status": "declined", "note_id": note.id}
        capability = self.registry.get(choice["capability"])
        if capability is None:
            return {"error": f"{choice['capability']} is no longer available."}
        params = {**(choice.get("params") or {}), **_strip_journal_args(args.arguments)}
        call = ToolCall(id=f"settle-{note.id}", name=capability.tool_name, arguments=params)
        outcome, error = await assistant.execute_capability(
            self.registry, self.db, self.user_id, self.thread_id, call, message_id=self.message_id
        )
        if error is not None:
            note.chosen_choice_id = None
            note.settled_line = None
            return {"error": error}
        if outcome.outcome is trust.TrustOutcome.noop:
            note.chosen_choice_id = None
            note.settled_line = None
            return {"status": "nothing_matched", "message": outcome.message}
        if outcome.outcome is trust.TrustOutcome.staged:
            # A destructive choice still waits for the owner's approval.
            note.choices = []
            note.pending_action_id = outcome.pending.id
            self.staged.append(outcome.pending.id)
            await self.db.flush()
            return {"status": "needs_ok", "note_id": note.id}
        if assistant.result_needs_clarification(outcome.result):
            note.chosen_choice_id = None
            note.settled_line = None
            return outcome.result.output
        ref_type, ref_id = _ref_from_output(capability, outcome.result.output)
        if outcome.action is not None:
            self.applied.append(outcome.action.id)
            self.actions.append(outcome.action)
            note.assistant_action_id = outcome.action.id
            note.state = NOTE_STATE_DONE
        else:
            note.state = NOTE_STATE_RESOLVED
        if ref_id is not None:
            note.ref_type, note.ref_id = ref_type, ref_id
        await self.db.flush()
        self.settled.append(note.id)
        return {"status": note.state, "note_id": note.id, "result": outcome.result.output}

    async def _add_prompt(self, arguments: dict) -> dict:
        args = _AddPromptArgs.model_validate(arguments)
        question = " ".join(args.question.split())
        key = _prompt_key(question)
        if any(p.ref_id == key for p in self.prompts.values()):
            return {"status": "exists"}
        open_journal = [
            p
            for p in self.prompts.values()
            if p.source == DIGEST_SOURCE_JOURNAL and p.status == DIGEST_STATUS_PENDING
        ]
        if len(open_journal) >= MAX_JOURNAL_PROMPTS:
            return {"status": "limit", "message": "The day already has enough prompts."}
        existing = (
            await self.db.execute(
                select(CoachingDigestItem).where(
                    CoachingDigestItem.user_id == self.user_id,
                    CoachingDigestItem.day == self.entry.date,
                    CoachingDigestItem.kind == JOURNAL_PROMPT_KIND,
                    CoachingDigestItem.ref_type == JOURNAL_PROMPT_REF_TYPE,
                    CoachingDigestItem.ref_id == key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            # Asked before (and since accepted or retired): never ask twice a day.
            return {"status": "exists"}
        prompt = CoachingDigestItem(
            user_id=self.user_id,
            day=self.entry.date,
            kind=JOURNAL_PROMPT_KIND,
            ref_type=JOURNAL_PROMPT_REF_TYPE,
            ref_id=key,
            statement="",
            question=question,
            status=DIGEST_STATUS_PENDING,
            source=DIGEST_SOURCE_JOURNAL,
        )
        self.db.add(prompt)
        await self.db.flush()
        self.prompts[prompt.id] = prompt
        self.prompts_added.append(prompt.id)
        return {"status": "added", "prompt_id": prompt.id}

    async def _retire_prompt(self, arguments: dict) -> dict:
        args = _RetirePromptArgs.model_validate(arguments)
        prompt = self.prompts.get(args.prompt_id)
        if prompt is None or prompt.status != DIGEST_STATUS_PENDING:
            return {"error": "That is not an open prompt."}
        prompt.status = DIGEST_STATUS_RETIRED
        await self.db.flush()
        self.prompts_retired.append(prompt.id)
        return {"status": "retired", "prompt_id": prompt.id}


def _strip_journal_args(arguments: dict | None) -> dict:
    return {k: v for k, v in (arguments or {}).items() if k not in _JOURNAL_ARGS}


def _read_message(
    entry: InputSource,
    lines: list[str],
    notes: list[JournalNote],
    prompts: list[CoachingDigestItem],
    past_day: bool,
) -> str:
    """The one user message a read sends: entry as context, then what it may act on."""
    parts = [
        f"JOURNAL ENTRY FOR {entry.date.isoformat()}"
        + (" (A PAST DAY)" if past_day else "")
        + " (context only):",
        entry.content.strip(),
        "",
        "TARGET LINES (new or changed since the last read; act only on these):",
        *[f"- {line}" for line in lines],
    ]
    open_notes = [n for n in notes if n.state == NOTE_STATE_NEEDS_OK and n.choices]
    done_notes = [n for n in notes if n.state == NOTE_STATE_DONE]
    if open_notes:
        parts += ["", "OPEN NOTES (waiting for the user; settle one if new writing answers it):"]
        for note in open_notes:
            choices = ", ".join(f"{c.get('id')}={c.get('label')!r}" for c in note.choices)
            parts.append(
                f"- note {note.id}: {note.label!r} from line {note.source_line!r}; "
                f"choices: {choices}"
            )
    if done_notes:
        parts += ["", "DONE NOTES (already applied; correct one if its line was edited):"]
        for note in done_notes:
            ref = f" ({note.ref_type} {note.ref_id})" if note.ref_id else ""
            settled = f", settled by line {note.settled_line!r}" if note.settled_line else ""
            parts.append(
                f"- note {note.id}: {note.label!r}{ref} from line {note.source_line!r}{settled}"
            )
    if prompts:
        parts += ["", "OPEN PROMPTS (retire one the writing already answers):"]
        parts += [f"- prompt {p.id}: {p.question!r}" for p in prompts]
    parts += ["", f"Lines starting {ASKED_PREFIX.strip()!r} are your own questions."]
    return "\n".join(parts)


async def read_entry(
    db: AsyncSession,
    user_id: str,
    entry: InputSource,
    targets: list[str],
    *,
    past_day: bool,
    llm: LLMClient | None = None,
    registry: CapabilityRegistry | None = None,
) -> JournalReadResult:
    """Read ``targets`` of ``entry`` as one silent Assistant turn.

    ``entry`` is the journal ``InputSource`` (its ``date`` is the entry day and
    its ``content`` the full text). ``llm`` and ``registry`` default to the
    Conversation's (``assistant.get_assistant_llm``, ``build_default_registry``);
    tests pass a scripted fake.
    """
    lines = [line for line in _target_lines(targets) if line in owner_lines_set(entry.content)]
    if not lines:
        return JournalReadResult(made_call=False)
    llm = llm or assistant.get_assistant_llm()
    registry = registry or build_default_registry()

    thread = await journal_thread(db, user_id, entry.date)
    notes = list(
        (
            await db.execute(
                select(JournalNote)
                .where(JournalNote.user_id == user_id, JournalNote.entry_date == entry.date)
                .order_by(JournalNote.created_at, JournalNote.id)
            )
        )
        .scalars()
        .all()
    )
    prompts = list(
        (
            await db.execute(
                select(CoachingDigestItem)
                .where(
                    CoachingDigestItem.user_id == user_id,
                    CoachingDigestItem.day == entry.date,
                    CoachingDigestItem.status == DIGEST_STATUS_PENDING,
                )
                .order_by(CoachingDigestItem.created_at, CoachingDigestItem.id)
            )
        )
        .scalars()
        .all()
    )
    content = _read_message(entry, lines, notes, prompts, past_day)
    user_message = await append_message(db, thread.id, "user", content)

    now_local = await local_now(db, user_id)
    # What Jarvis knows goes before the clock so the prefix caches (ADR-0060, AC7).
    everywhere_context = await turn_context.build(db, user_id, now_local)
    system_prompt = (
        assistant.system_prompt_for(now_local, memory_context=everywhere_context)
        + JOURNAL_READ_PROMPT
        + (PAST_DAY_PROMPT if past_day else "")
    )
    read = _Read(
        db=db,
        user_id=user_id,
        entry=entry,
        registry=registry,
        thread_id=thread.id,
        message_id=user_message.id,
        past_day=past_day,
        lines=lines,
        notes={note.id: note for note in notes},
        prompts={prompt.id: prompt for prompt in prompts},
    )
    loop = assistant.LoopResult()
    async for _event in assistant.run_loop(
        db,
        user_id=user_id,
        conversation_id=thread.id,
        message_id=user_message.id,
        chat_messages=[{"role": "user", "content": content}],
        system_prompt=system_prompt,
        llm=llm,
        registry=registry,
        result=loop,
        extra_tools=JOURNAL_TOOL_DEFINITIONS,
        shape_tools=lambda definitions: _with_journal_args(definitions, registry),
        handle_call=read.handle,
        correct_claims=False,
        limitation_text=content,
        purpose=PURPOSE_JOURNAL_READ,
    ):
        # A silent turn: tokens, views and confirmation cards go nowhere. The
        # margin shows the notes, read back by the notes route after the read.
        pass
    if loop.exhausted:
        logger.warning("Journal read exhausted the step budget user=%s day=%s", user_id, entry.date)
    await assistant.persist_turn(db, thread.id, loop.text_parts, [], read.actions)
    result = read.result()
    logger.info(
        "Journal read user=%s day=%s lines=%d applied=%d staged=%d notes=%d settled=%d "
        "corrected=%d prompts=+%d/-%d",
        user_id,
        entry.date,
        len(lines),
        len(result.applied_action_ids),
        len(result.staged_pending_action_ids),
        len(result.notes_created),
        len(result.notes_settled),
        len(result.notes_corrected),
        len(result.prompts_added),
        len(result.prompts_retired),
    )
    return result


def owner_lines_set(text: str) -> set[str]:
    """The stripped owner lines of ``text``: a target must still be one of them."""
    return {line.strip() for line in owner_lines(text)}


__all__ = ["JournalReadResult", "journal_thread", "read_entry"]
