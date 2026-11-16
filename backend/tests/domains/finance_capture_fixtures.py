"""Source-agnostic fixtures for the capture pipeline and review tests.

The pipeline core takes a parsed candidate plus raw evidence from any source
adapter. These helpers hand-build both with source ``gmail``, so the evidence →
candidate → review → accept path is covered without any parser or transport.
"""

from __future__ import annotations

from datetime import date, datetime

from app.core.effects import begin_effects, drain_effects
from app.domains.finance.capture import pipeline
from app.domains.finance.capture.candidate import ParsedCandidate

SOURCE = "gmail"
SPEND_DAY = date(2026, 10, 26)
RECEIVED = datetime(2026, 10, 26, 14, 0, 0)


def parsed(
    *,
    kind: str = "expense",
    amount_minor: int | None = 600_000,
    merchant: str | None = "CAR SERVICE",
    occurred_on: date | None = SPEND_DAY,
    account_last4: str | None = "2210",
    account_kind: str | None = "credit_card",
    reference_id: str | None = None,
    trusted: bool = True,
    note: str | None = None,
) -> ParsedCandidate:
    """A hand-built parsed candidate; defaults are trusted and complete."""
    return ParsedCandidate(
        parser_id="test",
        parser_version="test-1",
        kind=kind,
        amount_minor=amount_minor,
        merchant=merchant,
        occurred_on=occurred_on,
        account_last4=account_last4,
        account_kind=account_kind,
        reference_id=reference_id,
        trusted=trusted,
        note=note,
    )


async def ingest(
    db,
    user_id: str,
    candidate: ParsedCandidate | None,
    *,
    external_id: str = "gmail-1",
    body: str = "evidence body",
    received_at: datetime = RECEIVED,
    imported_history: bool = False,
):
    """Run one piece of evidence through the shared core; return (outcome, effects)."""
    begin_effects()
    outcome = await pipeline.ingest_parsed(
        db,
        user_id,
        source_name=SOURCE,
        external_message_id=external_id,
        sender="alerts@bank.example",
        subject="Transaction alert",
        body=body,
        received_at=received_at,
        parsed=candidate,
        imported_history=imported_history,
    )
    return outcome, drain_effects()
