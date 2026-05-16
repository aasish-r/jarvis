"""Tiny deterministic keyword classifier for reply-to-task fast path.

Returns None when the text doesn't match an unambiguous pattern, in which case
the caller should fall back to a classify-only LLM call.
"""

_COMPLETE = {"done", "✅", "complete", "completed", "mark done", "finished"}
_SKIP = {"skip", "skipped", "not today"}


def classify_keyword(text: str) -> dict | None:
    norm = text.strip().lower()
    if not norm:
        return None
    if norm in _COMPLETE:
        return {"action": "complete"}
    if norm in _SKIP or norm.startswith("skip "):
        reason = None
        if norm.startswith("skip ") and len(norm) > 5:
            reason = text.strip()[5:]
        elif norm.startswith("skipped ") and len(norm) > 8:
            reason = text.strip()[8:]
        return {"action": "skip", "skip_reason": reason}
    return None
