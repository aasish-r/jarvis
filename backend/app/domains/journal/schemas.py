from datetime import date, datetime

from pydantic import BaseModel


class JournalSave(BaseModel):
    text: str


class JournalSaveResponse(BaseModel):
    input_source_id: str
    saved_at: datetime


class JournalReceiptItem(BaseModel):
    entity_type: str
    entity_id: str
    label: str


class AutoAddedReceipt(BaseModel):
    """What one active extraction receipt added, as the Journal reads it."""

    receipt_id: str
    count: int
    items: list[JournalReceiptItem]
    suggestion_count: int


class JournalEntryResponse(BaseModel):
    input_source_id: str
    text: str
    date: date
    extraction_status: str
    saved_at: datetime
    # Present only when an active receipt exists for this entry; the journal
    # list read leaves it unset.
    auto_added: AutoAddedReceipt | None = None


class ExtractResponse(BaseModel):
    suggestion_count: int


class JournalDatesResponse(BaseModel):
    dates: list[date]


class ReceiptUndoItem(BaseModel):
    entity_type: str
    entity_id: str
    label: str
    # removed | kept | missing | unsupported
    status: str
    detail: str | None = None


class ReceiptUndoResponse(BaseModel):
    receipt_id: str
    # undone | already_undone
    status: str
    removed: int
    kept: int
    failed: int
    items: list[ReceiptUndoItem]
