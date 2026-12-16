"""Client-executed tool discovery: a small always-on core plus a searchable catalog.

ADR-0043. Every turn used to send all ~67 visible Capability definitions on every
model step (ADR-0041), about 19k input tokens per step. Instead, a turn starts
with a compact *core* of the high-frequency Capabilities plus one synthetic
meta-tool, ``assistant__search_tools``. When the model calls the meta-tool the
loop does not execute a domain action: it lists the matched Capabilities' full
definitions in the next model step's ``tools`` array, and the model then calls
the loaded tool normally through the trust spine.

Discovery is additive and model-driven, never a silent prefilter: the searchable
catalog is the whole visible registry, ``hidden`` is still the only exposure
switch, and a visible Capability the model names without searching still
resolves (so no request can be starved by a lexical guess). Only the schemas
offered up front are reduced.

This module is loop-level, not a Capability: it is deliberately absent from the
registry so trust, audit and unknown-capability paths are untouched.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import Capability, CapabilityRegistry

logger = logging.getLogger(__name__)

SEARCH_TOOL_NAME = "assistant__search_tools"


def core_tool_names(registry: CapabilityRegistry) -> tuple[str, ...]:
    """The always-on Capabilities, in registry (that is, model-facing) order."""
    return tuple(capability.name for capability in registry.all() if capability.core)


# The core is declared on each Capability (``core=True``), so the registry is the
# single source for both "this exists" and "always load it": the registry list and
# the always-on list can no longer drift apart. This derives the tuple from the
# default registry at import time; registry order is the model-facing order, so the
# prompt prefix stays stable and cacheable (a registry reorder costs one prompt-cache
# miss). Why each name is core — the production action frequencies, the reads
# included by judgement — lives in ADR-0043, its addendum, and ADR-0049.
CORE_TOOL_NAMES: tuple[str, ...] = core_tool_names(build_default_registry())

# The whole turn's tool array is capped so a model that keeps searching cannot
# grow the context without bound. 40 total leaves 21 loadable tools beside the
# 18-tool core and the meta-tool.
MAX_TOOL_DEFINITIONS = 40

# How many matches a query returns by default (and the meta-tool's documented
# range). The limit keeps one search result compact.
DEFAULT_SEARCH_LIMIT = 6
MAX_SEARCH_LIMIT = 10

# One-line descriptions in the manifest/results are truncated so the empty-query
# manifest stays ~1.5-2k tokens for the whole catalog.
_ONE_LINE_LIMIT = 80

# The empty-query manifest groups the 14 product domains. The `assistant`
# namespace is the loop's own affordance namespace (report_limitation, which is
# core), not a product module, so it is not listed; every non-core tool still
# appears in the manifest (pinned by tests).
META_NAMESPACE = "assistant"

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SQUASH_RE = re.compile(r"[\s._-]+")

SEARCH_TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": SEARCH_TOOL_NAME,
        "description": (
            "Find more Jarvis tools. Pass a short query (e.g. 'delete note', "
            "'goal progress') and optional domain; no query lists every tool by "
            "domain. Matches become callable next step."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What you need; omit to list all.",
                },
                "domain": {
                    "type": "string",
                    "description": "Optional domain, e.g. tasks, notes, fitness.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": MAX_SEARCH_LIMIT,
                    "default": DEFAULT_SEARCH_LIMIT,
                    "description": "Max matches (1-10).",
                },
            },
            "required": [],
        },
    },
}


class SearchToolsInput(BaseModel):
    """Arguments the model may pass to ``assistant__search_tools``."""

    query: str = ""
    domain: str | None = None
    limit: int = Field(default=DEFAULT_SEARCH_LIMIT, ge=1, le=MAX_SEARCH_LIMIT)


def is_search_tool_call(tool_name: str) -> bool:
    """Whether a model tool call is the discovery meta-tool (dotted or provider form)."""
    return tool_name in (SEARCH_TOOL_NAME, "assistant.search_tools")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _squash(text: str) -> str:
    """Normalise a name so ``tasks.create``, ``tasks__create`` and ``tasks create`` agree."""
    return _SQUASH_RE.sub("", text.strip().lower())


def _one_line(description: str, limit: int = _ONE_LINE_LIMIT) -> str:
    """Collapse a Capability description to one short, deterministic line."""
    text = " ".join(description.split())
    if len(text) <= limit:
        return text
    clipped = text[:limit]
    # Prefer cutting at a sentence boundary when one lands late enough.
    sentence, sep, _ = clipped.rpartition(". ")
    if sep and len(sentence) >= limit // 2:
        return f"{sentence}."
    # Otherwise cut at a word boundary so the line never ends mid-word.
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    return f"{clipped.rstrip(' .,;:')}…"


def _domain(capability: Capability) -> str:
    return capability.name.split(".", 1)[0]


def _visible(registry: CapabilityRegistry) -> list[Capability]:
    return [capability for capability in registry.all() if not capability.hidden]


def _manifest_domains(visible: list[Capability]) -> list[str]:
    """The product domains the empty-query manifest lists (excludes the meta namespace)."""
    return sorted({_domain(capability) for capability in visible} - {META_NAMESPACE})


@dataclass
class ToolDiscovery:
    """Per-turn discovery state: the core, the meta-tool, and loaded definitions.

    Create one per Conversation turn. ``tool_definitions()`` is what the loop
    offers the model; ``search()`` handles a meta-tool call and mutates the
    loaded set so the next step sees the matched definitions.
    """

    registry: CapabilityRegistry
    core_names: tuple[str, ...] = CORE_TOOL_NAMES
    max_tool_definitions: int = MAX_TOOL_DEFINITIONS
    _core: list[Capability] = field(init=False, repr=False)
    _loaded: list[Capability] = field(init=False, repr=False, default_factory=list)
    missing_core_tools: list[str] = field(init=False, repr=False, default_factory=list)

    def __post_init__(self) -> None:
        core: list[Capability] = []
        missing: list[str] = []
        for name in self.core_names:
            capability = self.registry.get(name)
            if capability is None or capability.hidden:
                missing.append(name)
            else:
                core.append(capability)
        if len(core) + 1 > self.max_tool_definitions:
            raise ValueError("max_tool_definitions leaves no room for loaded tools")
        # A renamed or hidden core tool silently shrinks the always-on surface;
        # tests pin the full core set, and a missing tool stays discoverable via
        # search, so this is reported rather than fatal at request time.
        if missing:
            logger.warning("Core tools missing from the registry (still searchable): %s", missing)
        self.missing_core_tools = missing
        self._core = core

    @property
    def loaded_names(self) -> list[str]:
        """Namespaced names loaded by discovery this turn, in load order."""
        return [capability.name for capability in self._loaded]

    def tool_definitions(self) -> list[dict[str, Any]]:
        """The model-facing tool array for this step: core, meta-tool, loaded."""
        definitions = [capability.tool_definition() for capability in self._core]
        definitions.append(SEARCH_TOOL_DEFINITION)
        definitions.extend(capability.tool_definition() for capability in self._loaded)
        return definitions

    def search(self, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Handle one ``assistant__search_tools`` call; return the tool result payload."""
        try:
            params = SearchToolsInput.model_validate(arguments or {})
        except ValidationError as exc:
            message = exc.errors()[0].get("msg", "invalid arguments")
            logger.info("Tool discovery rejected arguments=%r error=%s", arguments, message)
            return {
                "status": "invalid_arguments",
                "message": (
                    f"That search was invalid ({message}). Pass a short query and an "
                    f"optional domain and limit between 1 and {MAX_SEARCH_LIMIT}, or "
                    "call again with no arguments for the full tool list."
                ),
            }

        query = params.query.strip()
        domain = params.domain.strip().lower() if params.domain else None
        visible = _visible(self.registry)
        domains = _manifest_domains(visible)
        if domain is not None and domain not in domains:
            return self._no_match(
                query,
                domain,
                domains,
                reason=f"'{domain}' is not one of the available domains",
            )
        if not query:
            return self._manifest(domain)
        matches = self._rank(query, domain, visible)
        if not matches:
            return self._no_match(query, domain, domains)
        return self._load(matches, query, domain, params.limit)

    # -- search internals ---------------------------------------------------

    def _rank(self, query: str, domain: str | None, visible: list[Capability]) -> list[Capability]:
        """Deterministic ranking: an exact tool name wins, else token overlap.

        A tool that matches more of the query's distinct words ranks first; the
        weighted overlap (a name word counts 3, a description word 1) orders
        tools that match as many, and the name is the stable tie-break. Breadth
        leads because a strong match on some words must not bury the one tool
        that matches all of them: "delete focus session" used to rank
        ``planner.create_focus_session`` (two name words) and every other
        domain's ``delete`` tool ahead of ``planner.delete_slot``, the only tool
        that matched all three words, and it fell out of the six results
        (2026-12-15, the turn ended in report_limitation).
        """
        exact = self._find_exact(query, domain, visible)
        if exact is not None:
            return [exact]
        query_tokens = list(dict.fromkeys(token for token in _tokens(query) if len(token) > 2))
        if not query_tokens:
            return []
        scored: list[tuple[int, int, str, Capability]] = []
        for capability in visible:
            if domain is not None and _domain(capability) != domain:
                continue
            name_tokens = set(_tokens(capability.name))
            description_tokens = set(_tokens(capability.description))
            score = 0
            breadth = 0
            for token in query_tokens:
                if token in name_tokens:
                    score += 3
                    breadth += 1
                elif token in description_tokens:
                    score += 1
                    breadth += 1
            if score:
                scored.append((breadth, score, capability.name, capability))
        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return [capability for _, _, _, capability in scored]

    def _find_exact(
        self, query: str, domain: str | None, visible: list[Capability]
    ) -> Capability | None:
        target = _squash(query)
        if not target:
            return None
        for capability in visible:
            if domain is not None and _domain(capability) != domain:
                continue
            if target in (_squash(capability.name), _squash(capability.tool_name)):
                return capability
        return None

    def _load(
        self,
        matches: list[Capability],
        query: str,
        domain: str | None,
        limit: int,
    ) -> dict[str, Any]:
        """Append up to ``limit`` matches to the loaded set; return the result payload."""
        matches = matches[:limit]
        loaded_names = {capability.name for capability in self._core}
        loaded_names.update(capability.name for capability in self._loaded)
        room = self.max_tool_definitions - len(self.tool_definitions())
        newly_loaded: list[Capability] = []
        capped = False
        for capability in matches:
            if capability.name in loaded_names:
                continue
            if len(newly_loaded) >= room:
                capped = True
                continue
            newly_loaded.append(capability)
            loaded_names.add(capability.name)
        self._loaded.extend(newly_loaded)

        loaded_after = {capability.name for capability in self._core}
        loaded_after.update(capability.name for capability in self._loaded)
        payload: dict[str, Any] = {
            "status": "loaded",
            "query": query,
            "matches": [
                {
                    "tool": capability.tool_name,
                    "description": _one_line(capability.description),
                    "loaded": capability.name in loaded_after,
                }
                for capability in matches
            ],
        }
        narrow = f" in domain '{domain}'" if domain else ""
        if capped:
            payload["message"] = (
                f"Loaded {len(newly_loaded)} of {len(matches)} matching tools; the "
                f"turn's tool limit ({self.max_tool_definitions}) is reached, so the "
                "rest were not loaded. Use the tools you have or re-query more narrowly."
            )
        elif not newly_loaded:
            payload["message"] = (
                f"All {len(matches)} matching tools were already loaded; call any of them now."
            )
        else:
            payload["message"] = (
                f"Loaded {len(newly_loaded)} tool(s){narrow}. They are callable on your "
                "next step; call the best match now."
            )
        payload["capped"] = capped
        logger.info(
            "Tool discovery query=%r domain=%r matched=%s count=%d newly_loaded=%d capped=%s",
            query,
            domain,
            [capability.name for capability in matches],
            len(matches),
            len(newly_loaded),
            capped,
        )
        return payload

    def _manifest(self, domain: str | None) -> dict[str, Any]:
        """The grouped domain manifest: every visible tool, one line each.

        Each entry is ``"name: one-line description"`` (``[loaded]`` prefixed
        when it is already callable) so every visible tool fits in roughly 2k
        tokens. Core tools are listed too, so the manifest is a complete picture
        of what exists and the journal domain (whose only tool is core) is
        discoverable.
        """
        loaded_names = {capability.name for capability in self._core}
        loaded_names.update(capability.name for capability in self._loaded)
        grouped: dict[str, list[str]] = {}
        total = 0
        for capability in _visible(self.registry):
            capability_domain = _domain(capability)
            if capability_domain == META_NAMESPACE:
                continue
            if domain is not None and capability_domain != domain:
                continue
            line = f"{capability.tool_name}: {_one_line(capability.description)}"
            if capability.name in loaded_names:
                line = f"[loaded] {line}"
            grouped.setdefault(capability_domain, []).append(line)
            total += 1
        scope = f" in domain '{domain}'" if domain else ""
        payload = {
            "status": "manifest",
            "message": (
                f"All {total} tools{scope}, grouped by domain. Core tools are already "
                "loaded ([loaded]); call those now. To use any other entry, load it "
                "with a short query first, then call it on your next step."
            ),
            "domains": grouped,
        }
        logger.info(
            "Tool discovery manifest domain=%r domains=%s tools=%d",
            domain,
            list(grouped),
            total,
        )
        return payload

    def _no_match(
        self,
        query: str,
        domain: str | None,
        domains: list[str],
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Explicit no-match payload that tells the model how to recover."""
        where = f" in domain '{domain}'" if domain else ""
        why = f" ({reason})" if reason else ""
        query_part = f"query '{query}'" if query else "that search"
        logger.info("Tool discovery no_match query=%r domain=%r reason=%s", query, domain, reason)
        return {
            "status": "no_matches",
            "query": query,
            "domain": domain,
            "message": (
                f"No tools matched {query_part}{where}{why}. Try a broader or different "
                "query, or call assistant__search_tools with no query to see every "
                "available tool by domain."
            ),
            "available_domains": domains,
        }


def initial_tool_definitions(registry: CapabilityRegistry) -> list[dict[str, Any]]:
    """The core + meta-tool definitions a turn starts with (ADR-0043)."""
    return ToolDiscovery(registry).tool_definitions()


def manifest_payload(registry: CapabilityRegistry) -> dict[str, Any]:
    """The empty-query manifest for a registry (convenience for tests/tools)."""
    return ToolDiscovery(registry).search({})
