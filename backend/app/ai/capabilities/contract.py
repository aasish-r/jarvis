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


@dataclass(frozen=True)
class Capability:
    """A declared, runnable action the Assistant can take."""

    name: str
    description: str
    input_schema: type[BaseModel]
    permission_scope: PermissionScope
    run: CapabilityRunner
    output_schema: type[BaseModel] | None = None
    hidden: bool = False
    summarize: CapabilitySummarizer | None = None
    preview: CapabilityPreviewer | None = None
    """Optional async, context-aware summary for a destructive Capability.

    The trust spine awaits it while staging so the confirmation can carry a
    live match count and the readable criteria; it falls back to ``summarize``
    when absent, so every existing Capability is unchanged.
    """
    always_available: bool = False
    """Cross-cutting capabilities (e.g. limitation capture, generic views) that
    survive per-turn namespace subsetting. Routing ignores their descriptions so
    they never pull themselves into a turn's namespace match."""

    namespace: str | None = None
    """The routing namespace. Defaults to the first dotted segment of ``name``,
    so a Capability declares its namespace once in its name."""

    route_tokens: frozenset[str] = field(default_factory=frozenset)
    """Extra routing vocabulary beyond the tokens of ``name`` (e.g. domain
    synonyms such as ``dinner`` for nutrition). Empty means name-tokens only."""

    def __post_init__(self) -> None:
        if self.namespace is None:
            object.__setattr__(self, "namespace", self.name.split(".", 1)[0])
        if not isinstance(self.route_tokens, frozenset):
            object.__setattr__(self, "route_tokens", frozenset(self.route_tokens))

    @property
    def tool_name(self) -> str:
        """The provider-safe tool name. Namespaced names use dots; tools may not."""
        return self.name.replace(".", "__")

    def tool_definition(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.tool_name,
                "description": self.description,
                "parameters": self.input_schema.model_json_schema(),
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

    def in_namespace(self, namespace: str) -> list[Capability]:
        prefix = f"{namespace}."
        return [cap for name, cap in self._by_name.items() if name.startswith(prefix)]

    def all(self) -> list[Capability]:
        return list(self._by_name.values())

    def tool_definitions(self) -> list[dict[str, Any]]:
        return [
            capability.tool_definition()
            for capability in self._by_name.values()
            if not capability.hidden
        ]
