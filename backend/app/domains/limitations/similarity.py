"""Deterministic, local similarity for auto-merging Limitations.

The health domain asks a model to compare health issues before merging; doing the
same here would make Limitation capture non-hermetic and non-deterministic.
Limitations are short intent phrases, so local normalization plus token and
character overlap collapses near-duplicates without an embeddings API.
"""

import difflib
import re

# Filler tokens that carry no intent. Dropping them lets "please log a meal for
# me" and "log meal" collapse to the same normalized phrase.
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "can",
        "could",
        "do",
        "for",
        "from",
        "help",
        "i",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "please",
        "so",
        "that",
        "the",
        "to",
        "want",
        "with",
        "would",
        "you",
        "your",
    }
)
_NON_ALNUM = re.compile(r"[^a-z0-9\s]+")
_WHITESPACE = re.compile(r"\s+")
_KEY_SEPARATOR = re.compile(r"[^a-z0-9.]+")
_DOTS = re.compile(r"\.+")

# Two intents at or above this score are treated as the same request.
MERGE_THRESHOLD = 0.8


def normalize_intent(intent: str) -> str:
    """Lowercase, strip punctuation and filler words, and collapse whitespace."""
    cleaned = _NON_ALNUM.sub(" ", intent.casefold())
    tokens = [token for token in _WHITESPACE.split(cleaned) if token and token not in _STOPWORDS]
    return " ".join(tokens)


def normalize_capability_key(raw: str | None) -> str | None:
    """Canonicalize a capability key so cosmetic differences still group."""
    if raw is None:
        return None
    key = _KEY_SEPARATOR.sub("_", raw.casefold().strip())
    key = key.strip("._")
    return _DOTS.sub(".", key) or None


def intent_similarity(left: str, right: str) -> float:
    """Blend token-set overlap with sequence similarity. Deterministic and local."""
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left_tokens, right_tokens = set(left.split()), set(right.split())
    jaccard = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
    ratio = difflib.SequenceMatcher(None, left, right).ratio()
    return max(jaccard, ratio)
