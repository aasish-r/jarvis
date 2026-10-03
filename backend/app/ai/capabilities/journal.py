"""Capabilities over the journal domain.

Thin wrappers over ``app.domains.journal.service``; no domain logic lives here.
Writing appends to the day's entry via the domain's ``append_entry`` (creating
the entry when it does not exist yet), so the user's existing words are never
overwritten. The write declares no ``UndoSpec``: journal text is the user's own
prose, and the only available reversal would be a content-truncating restore the
Assistant should not offer silently.
"""

from datetime import date

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.journal import service as journal_service


class AppendJournalInput(BaseModel):
    text: str = Field(
        min_length=1,
        description="The journal passage to record, in the user's own words.",
    )
    entry_date: date | None = Field(
        default=None,
        description=(
            "Optional ISO date (YYYY-MM-DD) for the day's entry; defaults to the "
            "user's local today. Set it only when the user names another day."
        ),
    )


class AppendJournalOutput(BaseModel):
    input_source_id: str
    date: date
    created: bool
    extraction_status: str
    appended_text: str
    entry_length: int


@typed_runner(AppendJournalInput)
async def _run_append(context: CapabilityContext, params: AppendJournalInput) -> CapabilityResult:
    entry_date = params.entry_date or context.today
    existing = await journal_service.get_entry(context.db, context.user_id, entry_date)
    entry = await journal_service.append_entry(context.db, context.user_id, entry_date, params.text)
    output = AppendJournalOutput(
        input_source_id=entry.id,
        date=entry.date,
        created=existing is None,
        extraction_status=entry.extraction_status,
        appended_text=params.text,
        entry_length=len(entry.content),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


journal_append_capability = Capability(
    name="journal.append",
    description=(
        "Write a passage into the user's journal for a day, appending to that "
        "day's entry and creating it when it does not exist. Use this when the "
        "user asks you to journal something, record a reflection, or add to "
        "their journal. The write applies immediately."
    ),
    input_schema=AppendJournalInput,
    output_schema=AppendJournalOutput,
    permission_scope=PermissionScope.write,
    run=_run_append,
)
