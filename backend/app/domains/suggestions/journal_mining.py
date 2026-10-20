"""Deterministic mining of promises from journal entries (#181, Ruling 9).

The journal is a first-class capture source: it is where a commitment often
appears before the calendar or the conversation knows about it. It is also the
only source that needs a filter, because most journal sentences are not promises.
A sentence is classified three ways, deterministically — no LLM here:

- **explicit commitment** — a first-person future claim ("I'll run Tuesday").
  It becomes a ``Commitment(origin="journal")`` with the entry id, the quoted
  sentence and the entry date as provenance, so the coach can later say "you
  wrote on Tuesday…" instead of "you promised".
- **ambiguous intention** — a hedge ("I should", "I want to", "maybe I'll",
  "I've been meaning to"). It becomes one bell candidate ("did you mean that as a
  promise?"); approving it creates the commitment. A hedge must never be stored
  as a promise: that is how reading the journal becomes grading it.
- **reflection** — everything else. Reflection is valuable, but it is a signal
  for the coach, never a promise.

At most one commitment and one candidate come out of a single entry, and an
unchanged entry is never mined twice. The marker in ``mining_models`` stores the
content hash the last pass saw; editing the text re-mines only that entry.

The batch function is the scheduler seam. It lives here rather than in
``journal/`` so the journal domain keeps its one-way edge: nothing in
``journal/`` imports coaching. The journal write path stays untouched, so saving
an entry costs nothing extra and mining cannot block or fail a save.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.commitment_text import commitment_sentence, parse_due_at, split_sentences
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.core.time import today as user_today
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import Commitment
from app.domains.settings.consent import ConsentFamily
from app.domains.settings.service import may_read
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.mining_models import JournalMineMarker

logger = logging.getLogger(__name__)

# Phrases that name an intention without committing to it. "I should" is the
# canonical one; it is deliberately absent from the explicit-future pattern so
# the two classifications never overlap.
_AMBIGUOUS_INTENTION = re.compile(
    r"\b(?:i should|i want to|maybe i['’]ll|maybe i will"
    r"|i['’]ve been meaning to|i have been meaning to)\b",
    re.IGNORECASE,
)
_HEDGE_PREFIX = re.compile(
    r"^(?:i should(?: probably)?|i want to|maybe i['’]ll|maybe i will"
    r"|i['’]ve been meaning to|i have been meaning to)\s+",
    re.IGNORECASE,
)

# The statuses the batch pass considers. Anything else (``extracting``,
# ``failed``) is mid-flight or broken and is left to the extraction pipeline.
MINEABLE_STATUSES = ("pending", "stale", "extracted")


def content_hash(text: str) -> str:
    """Stable fingerprint of the entry text, so an unchanged entry is a no-op."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ambiguous_sentence(text: str) -> str | None:
    """Return the first non-question sentence that states a hedged intention."""
    for sentence in split_sentences(text):
        if sentence.endswith("?"):
            continue
        if _AMBIGUOUS_INTENTION.search(sentence):
            return sentence
    return None


def normalise_intention(sentence: str) -> str:
    """Turn the hedge into the promise at its centre, in the user's own words.

    "I should probably get back into running" → "get back into running". The
    original sentence is kept separately as the quote, so the bell can show what
    the user actually wrote and the commitment can be readable on approval.
    """
    remainder = _HEDGE_PREFIX.sub("", sentence.strip(), count=1).strip(" .")
    return remainder or sentence.strip()


@dataclass(frozen=True)
class JournalMining:
    """What one mining pass found, and whether it recorded the entry as mined.

    ``kind`` is one of ``commitment``, ``candidate``, ``reflection`` (processed,
    nothing to track), ``unchanged`` (marker already matched) or ``deferred``
    (a candidate was needed but the bell was full — retried next pass).
    """

    source_id: str
    kind: str
    quote: str | None = None
    commitment: Commitment | None = None
    candidate: Any | None = None

    @property
    def processed(self) -> bool:
        """True when the pass recorded a marker for this content version."""
        return self.kind in ("commitment", "candidate", "reflection")


async def _marker(db: AsyncSession, user_id: str, input_source_id: str) -> JournalMineMarker | None:
    result = await db.execute(
        select(JournalMineMarker).where(
            JournalMineMarker.user_id == user_id,
            JournalMineMarker.input_source_id == input_source_id,
        )
    )
    return result.scalars().first()


async def _journal_commitment(
    db: AsyncSession, user_id: str, input_source_id: str, quote: str
) -> Commitment | None:
    """The promise for this exact sentence of this exact entry, if already stored.

    The legacy extractor and an earlier mining pass can both have seen the same
    sentence. Dedupe is ``(source_id, source_quote)``, not just the marker, so a
    marker deleted or introduced later still cannot double-create the promise.
    """
    result = await db.execute(
        select(Commitment).where(
            Commitment.user_id == user_id,
            Commitment.source_id == input_source_id,
            Commitment.source_quote == quote,
        )
    )
    return result.scalars().first()


def _stamp_marker(marker: JournalMineMarker, digest: str) -> None:
    marker.content_hash = digest
    marker.mined_at = datetime.now(UTC).replace(tzinfo=None)


async def mine_entry(
    db: AsyncSession,
    user_id: str,
    entry: InputSource,
    *,
    today: date | None = None,
) -> JournalMining:
    """Mine one journal entry once per content version.

    Deterministic by design: the same text always yields the same classification.
    The caller owns the transaction; ``mine_pending_journals`` commits per entry.
    """
    if entry.user_id != user_id:
        raise ValueError("Journal entry belongs to another user.")
    if entry.type != "journal":
        raise ValueError("Only journal entries can be mined.")

    on = today if today is not None else await user_today(db, user_id)
    digest = content_hash(entry.content)
    marker = await _marker(db, user_id, entry.id)
    if marker is not None and marker.content_hash == digest:
        return JournalMining(source_id=entry.id, kind="unchanged")

    if not entry.content.strip():
        await _record_marker(db, user_id, entry.id, marker, digest)
        return JournalMining(source_id=entry.id, kind="reflection")

    sentence = commitment_sentence(entry.content)
    if sentence is not None:
        commitment = await _journal_commitment(db, user_id, entry.id, sentence)
        if commitment is None:
            due_at = parse_due_at(sentence, entry.date)
            commitment = await commitments_service.create_commitment(
                db,
                user_id,
                what=sentence,
                origin="journal",
                source_id=entry.id,
                source_quote=sentence,
                source_date=entry.date,
                due_at=due_at,
                check_back_at=(due_at + timedelta(days=1))
                if due_at is not None
                else entry.date + timedelta(days=1),
                today=on,
            )
        await _record_marker(db, user_id, entry.id, marker, digest)
        return JournalMining(
            source_id=entry.id, kind="commitment", quote=sentence, commitment=commitment
        )

    intention = ambiguous_sentence(entry.content)
    if intention is not None:
        candidate = await coaching_suggestions.create_coaching_candidate(
            db,
            user_id,
            input_source_id=entry.id,
            quote=intention,
            what=normalise_intention(intention),
            source_date=entry.date,
            today=on,
        )
        if candidate is None:
            # The bell is full. Do not stamp the marker: the candidate is still
            # wanted, so the next pass must be allowed to try again.
            logger.info("Journal candidate deferred user=%s entry=%s", user_id, entry.id)
            return JournalMining(source_id=entry.id, kind="deferred", quote=intention)
        await _record_marker(db, user_id, entry.id, marker, digest)
        return JournalMining(
            source_id=entry.id, kind="candidate", quote=intention, candidate=candidate
        )

    await _record_marker(db, user_id, entry.id, marker, digest)
    return JournalMining(source_id=entry.id, kind="reflection")


async def _record_marker(
    db: AsyncSession,
    user_id: str,
    input_source_id: str,
    marker: JournalMineMarker | None,
    digest: str,
) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    if marker is None:
        marker = JournalMineMarker(
            user_id=user_id,
            input_source_id=input_source_id,
            content_hash=digest,
            mined_at=now,
        )
        db.add(marker)
    else:
        _stamp_marker(marker, digest)
    await db.flush()
    write_effect(EffectResource.coaching)


async def mine_user_pending_journals(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> int:
    """Mine one user's unmined journal entries (the per-user local evening pass).

    Same rules as :func:`mine_pending_journals`, scoped so the scheduler can run
    it at each user's own 23:00 rather than at one server hour.
    """
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.extraction_status.in_(MINEABLE_STATUSES),
        )
        .order_by(InputSource.date.asc(), InputSource.id.asc())
    )
    entries = list(result.scalars().all())
    if not entries or not await may_read(db, user_id, ConsentFamily.JOURNAL):
        return 0
    markers = {
        marker.input_source_id: marker.content_hash
        for marker in (
            await db.execute(
                select(JournalMineMarker).where(
                    JournalMineMarker.user_id == user_id,
                    JournalMineMarker.input_source_id.in_([entry.id for entry in entries]),
                )
            )
        )
        .scalars()
        .all()
    }
    mined = 0
    for entry in entries:
        if not entry.content.strip() or markers.get(entry.id) == content_hash(entry.content):
            continue
        try:
            outcome = await mine_entry(db, user_id, entry, today=today)
            await db.commit()
            if outcome.processed:
                mined += 1
        except Exception:
            await db.rollback()
            logger.exception("Journal mining failed entry=%s user=%s", entry.id, user_id)
    return mined


async def mine_pending_journals(db: AsyncSession, *, today: date | None = None) -> int:
    """Mine every journal entry whose current text has not been mined yet.

    The scheduler runs this nightly after extraction. Each entry is committed on
    its own, so one bad entry cannot roll back the rest; an entry that raises is
    logged and left unmarked for the next pass. Returns the number of entries
    processed (unchanged, consent-off and deferred entries are not counted).

    Consent is enforced here, once per user: switching the journal family off
    stops new promises and candidates while keeping everything already stored.
    """
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.type == "journal",
            InputSource.extraction_status.in_(MINEABLE_STATUSES),
        )
        .order_by(InputSource.date.asc(), InputSource.id.asc())
    )
    entries = list(result.scalars().all())
    if not entries:
        return 0

    user_ids = {entry.user_id for entry in entries}
    markers = {
        marker.input_source_id: marker.content_hash
        for marker in (
            await db.execute(
                select(JournalMineMarker).where(
                    JournalMineMarker.user_id.in_(user_ids),
                    JournalMineMarker.input_source_id.in_([entry.id for entry in entries]),
                )
            )
        )
        .scalars()
        .all()
    }

    consent: dict[str, bool] = {}
    mined = 0
    for entry in entries:
        if not entry.content.strip():
            continue
        if markers.get(entry.id) == content_hash(entry.content):
            continue
        if entry.user_id not in consent:
            consent[entry.user_id] = await may_read(db, entry.user_id, ConsentFamily.JOURNAL)
        if not consent[entry.user_id]:
            continue
        try:
            outcome = await mine_entry(db, entry.user_id, entry, today=today)
            await db.commit()
            if outcome.processed:
                mined += 1
        except Exception:
            await db.rollback()
            logger.exception("Journal mining failed entry=%s user=%s", entry.id, entry.user_id)
    return mined
