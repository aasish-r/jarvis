"""Wire models for the phone capture surface (device ingest + review queue).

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


class DeviceCaptureItem(BaseModel):
    """One filtered notification or bank SMS uploaded by the Android client.

    The phone filters on-device to an allowlist and derives ``external_id`` from
    the message content, so a retry is idempotent. The server re-parses the raw
    text; nothing in the payload can write a financial fact directly.
    """

    external_id: str = Field(min_length=8, max_length=255)
    sender: str = Field(
        min_length=1,
        max_length=200,
        description="Android package name for notifications; bank sender id for SMS.",
    )
    title: str | None = Field(default=None, max_length=300)
    body: str = Field(min_length=1, max_length=2000)
    posted_at_ms: int = Field(ge=0, description="Device epoch milliseconds (UTC).")
    stage_only: bool = Field(
        default=False,
        description=(
            "Marks a one-time SMS history import. It does not weaken the "
            "trusted-complete auto-book gate (imported items use the same rule as "
            "live capture) and surfaces only as the review note when an item "
            "stages. Live capture omits this."
        ),
    )


class DeviceCaptureBatch(BaseModel):
    """One upload from a paired device: a small, filtered, single-source batch."""

    batch_version: int = Field(default=1, ge=1, le=1)
    source: Literal["phone", "sms"]
    items: list[DeviceCaptureItem] = Field(min_length=1, max_length=25)


class DeviceIngestReport(BaseModel):
    """What the ingest did with a batch; the phone logs this, nothing else."""

    accepted: int
    duplicates: int
    staged: int
    posted: int
    merged: int
    ignored: int
    parse_failed: int
    failed: int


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
