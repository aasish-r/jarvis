"""The Capability contract.

A Capability is a discrete action or query the Assistant can perform on the
user's behalf. It declares its own permission scope as metadata (ADR-0002) and
delegates to an existing domain service (ADR-0003). The Assistant resolves
Capabilities from a registry by namespaced name.
"""

import enum
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession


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


@dataclass
class CapabilityResult:
    """What a Capability returns: a model-facing payload plus any View References."""

    output: dict[str, Any]
    views: list[ViewReference] = field(default_factory=list)
    undo: UndoSpec | None = None


CapabilityRunner = Callable[[CapabilityContext, BaseModel], Awaitable[CapabilityResult]]
CapabilitySummarizer = Callable[[BaseModel], str]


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
    always_available: bool = False
    """Cross-cutting capabilities (e.g. limitation capture, generic views) that
    survive per-turn namespace subsetting. Routing ignores their descriptions so
    they never pull themselves into a turn's namespace match."""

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
        self._by_name = {capability.name: capability for capability in capabilities}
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
