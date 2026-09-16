"""Deterministic per-turn Capability routing (ticket #32).

As the Capability catalog grows, each Conversation turn routes the user's
message to one or more Capability namespaces and exposes only those namespaces'
tools to the model, keeping the active tool set small even when the catalog is
not. Routing stays a single agent (ADR-0002): it is a cheap, deterministic,
testable keyword match, not a second model.

A namespace matches on the tokens of its Capability names plus the curated
synonyms in ``routing_keywords``. It deliberately does not mine free-text
descriptions: generic prose words ("low", "current", "change") matched unrelated
turns and narrowed the tool set to the wrong namespace, silently starving the
right Capability of its tools. Cross-cutting Capabilities (``always_available``)
are kept exposed on every turn but are excluded from matching, so their
descriptions never drag a domain into a turn. When no namespace matches, the
router falls back to the full catalog: a general request never regresses.
"""

import re
from dataclasses import dataclass

from app.ai.capabilities.contract import Capability, CapabilityRegistry
from app.ai.capabilities.routing_keywords import NAMESPACE_ROUTING_KEYWORDS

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

        # A namespace's vocabulary is its Capability-name tokens (namespace-
        # defining, e.g. "tasks", "sleep") plus its curated synonyms. Both are
        # matched; free-text descriptions are intentionally never consulted.
        vocabulary_by_namespace: dict[str, set[str]] = {}
        for capability in routable:
            namespace = _namespace_of(capability)
            vocabulary_by_namespace.setdefault(namespace, set()).update(_tokens(capability.name))
        for namespace in vocabulary_by_namespace:
            vocabulary_by_namespace[namespace].update(
                _tokens(" ".join(NAMESPACE_ROUTING_KEYWORDS.get(namespace, ())))
            )

        message_tokens = _tokens(message)
        matched_namespaces = {
            namespace
            for namespace, vocabulary in vocabulary_by_namespace.items()
            if message_tokens & vocabulary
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
