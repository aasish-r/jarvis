"""Deterministic sentence and due-date parsing for journalled intentions.

This module is deliberately dependency-free (stdlib only). Journal mining
(``app/domains/suggestions/journal_mining.py``, #181) needs the sentence split,
the "is this a first-person future claim?" test and the small due-date parser to
turn a written line into a task candidate. Nothing here stores anything: a
detected intention is only ever offered to the user as a candidate.

"What counts as an intention" is a structural, deterministic signal, never an
LLM judgement: ``should``/``want``/``maybe`` are ambiguous intentions, not
statements of fact.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

# First-person future phrasing. "should" is deliberately absent: that is an
# ambiguous intention, which journal mining classifies separately.
_FIRST_PERSON_FUTURE = re.compile(
    r"\b(?:i['’]ll|i will|i['’]m going to|i am going to|i plan to|i['’]m planning to"
    r"|i intend to|i promise)\b",
    re.IGNORECASE,
)
# "Maybe I'll…" contains a future form but is a hedge, so it is an ambiguous
# intention rather than an explicit one.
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


def intent_sentence(text: str) -> str | None:
    """Return the first non-question sentence that makes a first-person future claim."""
    for sentence in split_sentences(text):
        if sentence.endswith("?"):
            continue
        if _HEDGED_FUTURE.search(sentence):
            continue
        if _FIRST_PERSON_FUTURE.search(sentence):
            return sentence
    return None


def parse_due_date(sentence: str, today: date) -> date | None:
    """Resolve the intention's own date from the sentence, if it names one.

    Deliberately small and deterministic: an explicit ISO date, "today",
    "tomorrow", or the next occurrence of a weekday. An intention with no date
    stays ``None``; the candidate then creates an undated task.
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
