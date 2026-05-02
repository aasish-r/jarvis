from datetime import date, datetime

from pydantic import BaseModel


class JournalSave(BaseModel):
    text: str


class JournalSaveResponse(BaseModel):
    input_source_id: str
    saved_at: datetime


class JournalEntryResponse(BaseModel):
    input_source_id: str
    text: str
    date: date
    extraction_status: str
    saved_at: datetime


class ExtractResponse(BaseModel):
    suggestion_count: int


class JournalDatesResponse(BaseModel):
    dates: list[date]
