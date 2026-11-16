"""Wire models for the capture review queue.

Amounts stay paise on the wire like the rest of finance. The review row carries
the evidence header (sender/subject/received_at) but never the raw body: the
body is encrypted evidence for the pipeline, not a UI payload.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domains.finance.schemas import TransactionResponse


class ReviewCandidateResponse(BaseModel):
    id: str
    source: str
    status: str
    kind: str
    amount_minor: int | None = None
    direction: str | None = None
    merchant: str | None = None
    occurred_on: date | None = None
    account_last4: str | None = None
    reference_id: str | None = None
    parser_version: str | None = None
    suggested_head_id: str | None = None
    suggested_head_name: str | None = None
    sender: str | None = None
    subject: str | None = None
    received_at: datetime | None = None
    note: str | None = None
    created_at: datetime


class GmailBackfillStatus(BaseModel):
    state: Literal["idle", "running", "done"]
    imported: int = 0
    window_start: date | None = None


class GmailExtractionStatus(BaseModel):
    """How far the extraction pass has read the stored mail ("Reading N of M")."""

    pending: int = 0  # stored, not read yet (pending or being read)
    processed: int = 0  # read: extracted, ignored or failed


class GmailConnectionStatus(BaseModel):
    status: Literal["disconnected", "active", "reauth_required"]
    email: str | None = None
    last_synced_at: datetime | None = None
    last_error: str | None = None
    backfill: GmailBackfillStatus = Field(
        default_factory=lambda: GmailBackfillStatus(state="idle", imported=0)
    )
    extraction: GmailExtractionStatus = Field(default_factory=GmailExtractionStatus)


class GmailConnectResponse(BaseModel):
    auth_url: str


class AcceptCandidateRequest(BaseModel):
    head_id: str | None = Field(default=None, description="Override the suggested Head.")
    head: str | None = Field(
        default=None, description="Override with a Head name instead of an id."
    )
    direction: Literal["expense", "refund", "income", "transfer"] | None = Field(
        default=None,
        description="Override the direction for a staged unknown candidate.",
    )


class AcceptCandidateResponse(BaseModel):
    candidate: ReviewCandidateResponse
    transaction: TransactionResponse | None = None
