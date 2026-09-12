"""Deterministic per-turn Capability routing (ticket #32).

As the Capability catalog grows, each Conversation turn routes the user's
message to one or more Capability namespaces and exposes only those namespaces'
tools to the model, keeping the active tool set small even when the catalog is
not. Routing stays a single agent (ADR-0002): it is a cheap, deterministic,
testable keyword match over Capability names and descriptions, not a second
model.

Namespaces and their keywords are derived from the registry on every call, so a
Capability added by another branch is routable without editing this module.
Cross-cutting Capabilities (``always_available``) are kept exposed on every turn
but are excluded from matching, so their descriptions never drag a domain into a
turn. When no namespace matches, the router falls back to the full catalog: a
general request never regresses.
"""

import re
from dataclasses import dataclass

from app.ai.capabilities.contract import Capability, CapabilityRegistry

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Words that carry no routing signal. Dropping them keeps the keyword match from
# tripping on prose that appears in almost every Capability description.
_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "again",
        "all",
        "also",
        "and",
        "any",
        "are",
        "ask",
        "asked",
        "asks",
        "back",
        "been",
        "before",
        "being",
        "between",
        "both",
        "but",
        "can",
        "cannot",
        "could",
        "did",
        "does",
        "doing",
        "done",
        "each",
        "every",
        "for",
        "from",
        "get",
        "gets",
        "give",
        "given",
        "got",
        "had",
        "has",
        "have",
        "her",
        "here",
        "him",
        "his",
        "how",
        "into",
        "its",
        "just",
        "like",
        "make",
        "made",
        "may",
        "might",
        "more",
        "most",
        "must",
        "need",
        "never",
        "new",
        "none",
        "not",
        "now",
        "off",
        "one",
        "only",
        "onto",
        "other",
        "our",
        "out",
        "over",
        "own",
        "put",
        "same",
        "she",
        "should",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "thing",
        "things",
        "this",
        "those",
        "through",
        "too",
        "under",
        "up",
        "use",
        "used",
        "user",
        "users",
        "very",
        "was",
        "were",
        "what",
        "when",
        "whenever",
        "where",
        "which",
        "while",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in _TOKEN_RE.findall(text.lower())
        if token not in _STOPWORDS and len(token) > 2
    }


def _namespace_of(capability: Capability) -> str:
    return capability.name.split(".", 1)[0]


@dataclass(frozen=True)
class RoutingDecision:
    """The Capabilities a turn exposes, and why."""

    namespaces: tuple[str, ...]
    capabilities: tuple[Capability, ...]
    matched: bool

    @property
    def fallback(self) -> bool:
        return not self.matched


class CapabilityRouter:
    """Routes a message to Capability namespaces by keyword matching."""

    def route(self, message: str, registry: CapabilityRegistry) -> RoutingDecision:
        capabilities = [capability for capability in registry.all() if not capability.hidden]
        cross_cutting_names = {
            capability.name for capability in capabilities if capability.always_available
        }
        routable = [capability for capability in capabilities if not capability.always_available]

        # Capability-name tokens are namespace-defining (e.g. "tasks", "sleep"),
        # so they always discriminate. Description tokens are only used when
        # unique to one namespace: a word shared across namespaces ("show",
        # "log", "tasks" mentioned in the planner blurb) carries no signal and
        # would otherwise drag every domain into a turn.
        name_tokens_by_namespace: dict[str, set[str]] = {}
        desc_tokens_by_namespace: dict[str, set[str]] = {}
        for capability in routable:
            namespace = _namespace_of(capability)
            name_tokens_by_namespace.setdefault(namespace, set()).update(_tokens(capability.name))
            desc_tokens_by_namespace.setdefault(namespace, set()).update(
                _tokens(capability.description)
            )

        namespaces_by_desc_token: dict[str, set[str]] = {}
        for namespace, tokens in desc_tokens_by_namespace.items():
            for token in tokens:
                namespaces_by_desc_token.setdefault(token, set()).add(namespace)
        discriminating_desc = {
            token for token, owners in namespaces_by_desc_token.items() if len(owners) == 1
        }

        message_tokens = _tokens(message)
        matched_namespaces = {
            namespace
            for namespace, name_tokens in name_tokens_by_namespace.items()
            if (message_tokens & name_tokens)
            or (message_tokens & desc_tokens_by_namespace[namespace] & discriminating_desc)
        }

        if not matched_namespaces:
            namespaces = {_namespace_of(capability) for capability in capabilities}
            return RoutingDecision(
                namespaces=tuple(sorted(namespaces)),
                capabilities=tuple(capabilities),
                matched=False,
            )

        selected = [
            capability
            for capability in capabilities
            if capability.name in cross_cutting_names
            or _namespace_of(capability) in matched_namespaces
        ]
        namespaces = tuple(sorted({_namespace_of(capability) for capability in selected}))
        return RoutingDecision(namespaces=namespaces, capabilities=tuple(selected), matched=True)
