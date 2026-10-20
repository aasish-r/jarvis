"""Deterministic fallback capture of a promise in the user's own message.

``CommitmentCapture`` is a turn policy in the ADR-0015 style: a small stateful
object the assistant loop consults once, after the model's steps, when the model
did not call ``coaching.commit`` itself. It is deliberately not an LLM: a
first-person future sentence ("I'll run Tuesday and Thursday") is a structural
signal, and the fallback must never invent a promise the user did not make.

The policy is idempotent with the explicit path and the planning hooks — every
route stamps the user message id, so a second capture for the same message is a
no-op.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import Commitment

logger = logging.getLogger(__name__)

# First-person future phrasing. "should" is deliberately absent: that is an
# ambiguous intention (a journal candidate, #181), not a promise.
_FIRST_PERSON_FUTURE = re.compile(
    r"\b(?:i['’]ll|i will|i['’]m going to|i am going to|i plan to|i['’]m planning to"
    r"|i intend to|i promise)\b",
    re.IGNORECASE,
)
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


def commitment_sentence(text: str) -> str | None:
    """Return the first non-question sentence that makes a first-person future claim."""
    for raw in _SENTENCE_SPLIT.split(text.strip()):
        sentence = raw.strip()
        if not sentence or sentence.endswith("?"):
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


@dataclass
class CommitmentCapture:
    """Capture a promise the model did not explicitly commit to this turn."""

    explicit_commit: bool = False

    def record_explicit_commit(self) -> None:
        """The model called ``coaching.commit``; never add a fallback row."""
        self.explicit_commit = True

    async def capture_if_needed(
        self,
        db: AsyncSession,
        user_id: str,
        *,
        message_id: str | None,
        text: str,
        today: date,
    ) -> Commitment | None:
        """Store the message's promise once, unless an earlier route stored it."""
        if self.explicit_commit:
            return None
        sentence = commitment_sentence(text)
        if sentence is None:
            return None
        existing = await commitments_service.get_commitment_by_source_message(
            db, user_id, message_id
        )
        if existing is not None:
            return None
        return await commitments_service.create_commitment(
            db,
            user_id,
            what=sentence,
            origin="conversation",
            due_at=parse_due_at(sentence, today),
            source_message_id=message_id,
            today=today,
        )
