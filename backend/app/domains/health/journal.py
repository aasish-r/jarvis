from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource
from app.domains.health.models import HealthOccurrence
from app.domains.health.occurrences import create_occurrence
from app.domains.health.schemas import HealthOccurrenceCreate, HealthSuggestionConfirmRequest
from app.domains.suggestions.models import Suggestion

HEALTH_SUGGESTION_DOMAINS = {
    "physical_health_issue": "physical",
    "mental_health_issue": "mental",
}


async def confirm_health_suggestion(
    db: AsyncSession,
    user_id: str,
    suggestion_id: str,
    request: HealthSuggestionConfirmRequest,
) -> HealthOccurrence:
    suggestion = (
        await db.execute(
            select(Suggestion).where(Suggestion.id == suggestion_id, Suggestion.user_id == user_id)
        )
    ).scalar_one_or_none()
    if suggestion is None:
        raise LookupError("Suggestion not found")
    if HEALTH_SUGGESTION_DOMAINS.get(suggestion.type) != request.domain:
        raise ValueError("Suggestion domain does not match request")

    source = None
    if suggestion.input_source_id:
        source = (
            await db.execute(
                select(InputSource).where(
                    InputSource.id == suggestion.input_source_id,
                    InputSource.user_id == user_id,
                    InputSource.type == "journal",
                )
            )
        ).scalar_one_or_none()
    if source is None:
        raise ValueError("Health suggestion must come from a journal entry")

    values = request.model_dump(exclude={"source_excerpt"}, exclude_none=True)
    values["start_date"] = (
        request.start_date or (suggestion.parsed_data or {}).get("start_date") or source.date
    )
    payload = HealthOccurrenceCreate(**values)
    _, occurrence = await create_occurrence(
        db,
        user_id,
        payload,
        source_type="journal",
        source_journal_id=source.id,
        source_suggestion_id=suggestion.id,
        source_excerpt=(suggestion.parsed_data or {}).get("source_excerpt")
        or request.source_excerpt,
    )
    if suggestion.status == "pending":
        suggestion.status = "approved"
        suggestion.resolved_at = datetime.now(UTC)
        await db.flush()
    return occurrence
