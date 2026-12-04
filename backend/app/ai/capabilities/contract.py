"""The Capability contract.

A Capability is a discrete action or query the Assistant can perform on the
user's behalf. It declares its own permission scope as metadata (ADR-0002) and
delegates to an existing domain service (ADR-0003). The Assistant resolves
Capabilities from a registry by namespaced name.
"""

from __future__ import annotations

import enum
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.ai.llm import LLMClient
    from app.domains.memory.schemas import MemoryDomain


class PermissionScope(enum.StrEnum):
    """How risky a Capability is.

    ``read`` runs freely, ``write`` auto-applies and is undoable, and
    ``destructive`` is gated behind a persisted confirmation (see
    ``app.ai.trust``).
    """

    read = "read"
    write = "write"
    destructive = "destructive"


@dataclass(frozen=True)
class ViewReference:
    """A compact pointer to a View Component rendered in a Conversation turn."""

    component_id: str
    title: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"component_id": self.component_id, "title": self.title, "params": self.params}


@dataclass(frozen=True)
class UndoSpec:
    """How to reverse a reversible write: the Capability to run and its params.

    A write Capability returns one of these so the Assistant can offer an undo
    affordance in the Conversation without knowing anything about the domain.
    """

    capability: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class CapabilityContext:
    """The ambient dependencies a Capability runs against."""

    db: AsyncSession
    user_id: str
    today: date
    """The user-local date for this turn, resolved once by the trust seam when
    the Capability runs (P0-B2/#67). Capabilities must read this instead of the
    database or server clock."""
    message_id: str | None = None
    """The persisted user message this Capability is running under, when known.

    Provenance for writes that claim "the user said this" (task capture, first):
    the user's message exists before the turn's tool calls, so the trust seam
    threads its id through. ``None`` for approved pending
    actions and undos, whose provenance is the pending/action row (#176 I4)."""
    llm_factory: Callable[[str | None], LLMClient] | None = None
    """Builds the model client for a Capability's own model call (ADR-0010).

    The trust seam injects ``get_llm_client`` here, so a Capability asks this
    context for a client instead of constructing an adapter mid-run. ``None``
    means the context was built directly (tests, scripts); ``llm`` then falls
    back to the production factory lazily."""

    def llm(self, alias: str | None = None) -> LLMClient:
        """Resolve a model client through the injected seam (ADR-0010).

        ``alias`` is a settings model alias (for example
        ``settings.planning_model``); ``None`` means the default model. The
        fallback imports ``get_llm_client`` inside the call so it stays
        patchable at ``app.ai.llm.get_llm_client`` and this contract keeps its
        module-load import graph free of app modules.
        """
        if self.llm_factory is not None:
            return self.llm_factory(alias)
        from app.ai.llm import get_llm_client

        return get_llm_client(alias)


@dataclass
class CapabilityResult:
    """What a Capability returns: a model-facing payload plus any View References."""

    output: dict[str, Any]
    views: list[ViewReference] = field(default_factory=list)
    undo: UndoSpec | None = None


@dataclass(frozen=True)
class ConfirmationItem:
    """One affected record named on a destructive Capability's confirmation.

    The inline card lists these under the summary (mockup B4), so a bulk action
    shows exactly which rows it will touch. ``id`` is the record's identifier;
    ``label`` is its human name (a task title). Kept dependency-free so the
    contract does not import any domain model.
    """

    id: str
    label: str

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label}


@dataclass(frozen=True)
class CapabilityPreview:
    """A destructive Capability's context-aware preview for its confirmation.

    ``summary`` is the one-line card copy (the match count plus the readable
    criteria) and ``items`` are the affected records the card lists by name;
    ``stage`` is False when the predicate matched nothing, so the trust spine
    reports the no-op instead of staging an empty confirmation.
    """

    summary: str
    stage: bool = True
    items: list[ConfirmationItem] = field(default_factory=list)


CapabilityRunner = Callable[[CapabilityContext, BaseModel], Awaitable[CapabilityResult]]
CapabilitySummarizer = Callable[[BaseModel], str]
CapabilityPreviewer = Callable[[CapabilityContext, BaseModel], Awaitable[CapabilityPreview]]
MemoryDomainResolver = Callable[[BaseModel], "MemoryDomain | None"]
"""Picks a call's memory domain from its validated params, or ``None`` for none."""


def typed_previewer(
    input_model: type[BaseModel],
) -> Callable[
    [Callable[[CapabilityContext, Any], Awaitable[CapabilityPreview]]], CapabilityPreviewer
]:
    """Turn a typed ``preview(context, params: InputModel)`` body into a previewer.

    Mirrors ``typed_runner``: params are validated by the caller, so this is a
    defensive single seam rather than a per-previewer ``assert``.
    """

    def decorate(
        preview: Callable[[CapabilityContext, Any], Awaitable[CapabilityPreview]],
    ) -> CapabilityPreviewer:
        async def previewer(context: CapabilityContext, params: BaseModel) -> CapabilityPreview:
            if not isinstance(params, input_model):
                raise TypeError(
                    f"{getattr(preview, '__name__', 'capability previewer')} expected "
                    f"{input_model.__name__}, got {type(params).__name__}"
                )
            return await preview(context, params)

        return previewer

    return decorate


def typed_runner(
    input_model: type[BaseModel],
) -> Callable[[Callable[[CapabilityContext, Any], Awaitable[CapabilityResult]]], CapabilityRunner]:
    """Turn a typed ``run(context, params: InputModel)`` body into a CapabilityRunner.

    Callers validate params against ``input_schema`` before they reach a runner
    (``app.ai.assistant``, the pending-action route, and the undo route), so the
    check here is a defensive single seam rather than a per-runner ``assert``.
    """

    def decorate(
        run: Callable[[CapabilityContext, Any], Awaitable[CapabilityResult]],
    ) -> CapabilityRunner:
        async def runner(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
            if not isinstance(params, input_model):
                raise TypeError(
                    f"{getattr(run, '__name__', 'capability runner')} expected "
                    f"{input_model.__name__}, got {type(params).__name__}"
                )
            return await run(context, params)

        return runner

    return decorate


def _strip_schema_noise(value: Any) -> Any:
    """Drop pydantic's human-facing schema keys from a JSON-schema subtree.

    ``title`` is a humanized annotation **only when its value is a string**
    (``"title": "Title"``). A key named ``title`` whose value is a schema object
    is a *property name*, not noise: deleting it used to drop the ``title``
    argument from ``tasks.create``/``tasks.update``/… while leaving it in
    ``required`` (fixed 2026-10-27, ADR-0042 addendum). The string check is what
    tells the two apart, and it applies at every nesting level.

    ``default: null`` restates that an ``anyOf`` branch already makes a field
    optional; the pydantic model still supplies the default and validates the
    same arguments, so the tool call behaves identically without it.
    """
    if isinstance(value, dict):
        return {
            key: _strip_schema_noise(item)
            for key, item in value.items()
            if not (key == "title" and isinstance(item, str))
            and not (key == "default" and item is None)
        }
    if isinstance(value, list):
        return [_strip_schema_noise(item) for item in value]
    return value


def _provider_schema(input_schema: type[BaseModel]) -> dict[str, Any]:
    """The input schema exactly as a model provider needs to see it.

    Also drops model docstrings (the schema root's and each ``$defs`` entry's
    ``description``): those are notes for developers reading pydantic, and the
    actionable text belongs in the Capability description where the model reads
    it. Field descriptions are kept. The tool surface ships on every model step,
    so this trimming compounds per turn (ADR-0042).
    """
    schema = _strip_schema_noise(input_schema.model_json_schema())
    schema.pop("description", None)
    for definition in schema.get("$defs", {}).values():
        definition.pop("description", None)
    return schema


@dataclass(frozen=True)
class Capability:
    """A declared, runnable action the Assistant can take."""

    name: str
    description: str
    input_schema: type[BaseModel]
    permission_scope: PermissionScope
    run: CapabilityRunner
    output_schema: type[BaseModel] | None = None
    label: str | None = None
    """A short human verb phrase for the owner ("Rename account", "Log meal").

    Sentence case, at most 4 words, never a capability name. The receipt, the Undo
    button, the "Undone — …" line and ``trust.summarize`` use it, so a tool name never
    reaches the UI. Required on every write the owner can see (not ``read``, not
    internal or hidden); internal undo capabilities leave it ``None``.
    """
    hidden: bool = False
    core: bool = False
    """Always loaded without a discovery step (ADR-0043 addendum, ADR-0049)."""
    summarize: CapabilitySummarizer | None = None
    preview: CapabilityPreviewer | None = None
    """Optional async, context-aware summary for a destructive Capability.

    The trust spine awaits it while staging so the confirmation can carry a
    live match count and the readable criteria; it falls back to ``summarize``
    when absent, so every existing Capability is unchanged.
    """
    day_param: str | None = None
    """The input field naming the local day a logged record happened on.

    Set on a write whose runner fills a missing day from today (``fitness.log_workout``
    ``date``, ``finance.log_expense`` ``occurred_on``). A caller that runs the write
    later than, or for another day than, the words it came from (a journal note's
    choice, #549) fills it with that day instead of leaving it to today.
    """
    reports: bool = False
    """A read whose result is the answer itself, relayed as prose with no View Component.

    Its figures read as past-tense facts ("3 blocks completed", "5 pauses
    recorded"), which the turn's unbacked-claim check would take for a write the
    model made up. A turn whose only Capability calls are reports is answering,
    not claiming, so that check stands down for it; any other call restores it.
    """
    memory_domain: MemoryDomain | MemoryDomainResolver | None = None
    """Which memories ride on this Capability's result (#552, ADR-0060).

    A domain (``"planning"``, ``"money"``, ``"health"``, ``"food"``), or a function of
    the call's validated params that returns one or ``None`` (a task write that
    schedules a time is Planning; one that only adds to a list is not). The loop
    attaches that domain's active memories to the first successful result of a
    tagged call in a turn, once per domain. ``None`` (the default) attaches nothing.
    """

    def memory_domain_for(self, params: BaseModel) -> str | None:
        """The memory domain this call loads, resolved from its params."""
        if self.memory_domain is None or isinstance(self.memory_domain, str):
            return self.memory_domain
        return self.memory_domain(params)

    @property
    def tool_name(self) -> str:
        """The provider-safe tool name. Namespaced names use dots; tools may not."""
        return self.name.replace(".", "__")

    def tool_definition(self, parameters: type[BaseModel] | None = None) -> dict[str, Any]:
        """The provider-facing tool definition for one Capability.

        ``parameters`` overrides the argument schema while keeping this
        Capability's name and description. The one-shot parse harness passes its
        own draft model — the Capability input plus parse-only inference fields —
        so every shared field still has exactly one definition (ADR-0047).
        """
        return {
            "type": "function",
            "function": {
                "name": self.tool_name,
                "description": self.description,
                "parameters": _provider_schema(parameters or self.input_schema),
            },
        }


class CapabilityRegistry:
    """Resolves Capabilities by namespaced name or provider tool name."""

    def __init__(self, capabilities: list[Capability] | tuple[Capability, ...] = ()):
        self._by_name: dict[str, Capability] = {}
        for capability in capabilities:
            if capability.name in self._by_name:
                raise ValueError(f"Duplicate Capability name: {capability.name!r}")
            self._by_name[capability.name] = capability
        self._by_tool = {capability.tool_name: capability for capability in capabilities}

    def get(self, name: str) -> Capability | None:
        return self._by_name.get(name)

    def resolve_tool(self, tool_name: str) -> Capability | None:
        return self._by_tool.get(tool_name) or self._by_name.get(tool_name)

    def all(self) -> list[Capability]:
        return list(self._by_name.values())

    def tool_definitions(self) -> list[dict[str, Any]]:
        return [
            capability.tool_definition()
            for capability in self._by_name.values()
            if not capability.hidden
        ]
