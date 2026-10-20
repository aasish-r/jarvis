"""Deterministic fallback capture of a promise in the user's own message.

``CommitmentCapture`` is a turn policy in the ADR-0015 style: a small stateful
object the assistant loop consults once, after the model's steps, when the model
did not call ``coaching.commit`` itself. It is deliberately not an LLM: a
first-person future sentence ("I'll run Tuesday and Thursday") is a structural
signal, and the fallback must never invent a promise the user did not make.

The policy is idempotent with the explicit path and the planning hooks — every
route stamps the user message id, so a second capture for the same message is a
no-op.

The sentence split and due-date parser live in ``app.ai.commitment_text`` so the
journal miner (#181) reuses exactly this logic instead of growing a second,
subtly different copy.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.commitment_text import commitment_sentence, parse_due_at
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import Commitment

logger = logging.getLogger(__name__)

__all__ = ["CommitmentCapture", "commitment_sentence", "parse_due_at"]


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
