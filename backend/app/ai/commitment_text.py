"""Deterministic sentence and date parsing for first-person promises.

This module is deliberately dependency-free (stdlib only). Both the turn
fallback (``app.ai.commitment_capture``) and journal mining (#181) need the same
sentence split, the same "is this a first-person future claim?" test and the same
small due-date parser. Keeping them here means the journal cannot drift from the
conversation: a sentence captured from chat and the same sentence written in the
journal resolve to the same wording and the same date.

"What is a promise" is a structural, deterministic signal, never an LLM
judgement: ``should``/``want``/``maybe`` are ambiguous intentions (journal
candidates, #181), not commitments.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

# First-person future phrasing. "should" is deliberately absent: that is an
# ambiguous intention (a journal candidate, #181), not a promise.
_FIRST_PERSON_FUTURE = re.compile(
    r"\b(?:i['’]ll|i will|i['’]m going to|i am going to|i plan to|i['’]m planning to"
    r"|i intend to|i promise)\b",
    re.IGNORECASE,
)
# "Maybe I'll…" contains a future form but is a hedge, not a promise: it belongs
# to journal candidates (#181) and must not be captured as a commitment.
_HEDGED_FUTURE = re.compile(r"\bmaybe\s+i(?:['’]ll| will)\b", re.IGNORECASE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
_WEEKDAY_RE = re.compile(r"\b(" + "|".join(_WEEKDAYS) + r")\b", re.IGNORECASE)


def split_sentences(text: str) -> list[str]:
    """Split free text on sentence punctuation, preserving the punctuation.

    A blank or whitespace-only input yields no sentences rather than one empty
    one, so callers can scan the list without an extra guard.
    """
    return [
        sentence.strip() for sentence in _SENTENCE_SPLIT.split(text.strip()) if sentence.strip()
    ]


def commitment_sentence(text: str) -> str | None:
    """Return the first non-question sentence that makes a first-person future claim."""
    for sentence in split_sentences(text):
        if sentence.endswith("?"):
            continue
        if _HEDGED_FUTURE.search(sentence):
            continue
        if _FIRST_PERSON_FUTURE.search(sentence):
            return sentence
    return None


def parse_due_at(sentence: str, today: date) -> date | None:
    """Resolve the promise's own date from the sentence, if it names one.

    Deliberately small and deterministic: an explicit ISO date, "today",
    "tomorrow", or the next occurrence of a weekday. A promise with no date
    stays ``None`` (``check_back_at`` then defaults to tomorrow).
    """
    iso = _ISO_DATE.search(sentence)
    if iso is not None:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
    lowered = sentence.lower()
    if re.search(r"\btomorrow\b", lowered):
        return today + timedelta(days=1)
    if re.search(r"\btoday\b", lowered):
        return today
    weekday = _WEEKDAY_RE.search(lowered)
    if weekday is not None:
        target = _WEEKDAYS[weekday.group(1).lower()]
        return today + timedelta(days=(target - today.weekday()) % 7 or 7)
    return None
