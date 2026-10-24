from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cross_domain_reads import Suggestion
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.domains.health.models import HealthOccurrence
from app.domains.health.occurrences import create_occurrence
from app.domains.health.schemas import HealthOccurrenceCreate, HealthSuggestionConfirmRequest

HEALTH_SUGGESTION_DOMAINS = {
    "physical_health_issue": "physical",
    "mental_health_issue": "mental",
}


class HealthSuggestionAlreadyResolvedError(Exception):
    """A health confirm targeted a suggestion that is no longer pending.

    Only a ``pending`` health suggestion may materialize an occurrence through
    this route. An ``approved``/``dismissed`` row was already resolved — possibly
    by the generic suggestion-approve path, whose occurrence carries no
    ``source_suggestion_id`` (the dedupe key this route writes) — so confirming
    it again would materialize a second occurrence.
    """

    def __init__(self, status: str) -> None:
        self.status = status
        super().__init__(f"Suggestion is already {status}")


def validate_health_extracted_item(
    suggestion: Suggestion, source_date: date
) -> HealthOccurrenceCreate:
    domain = HEALTH_SUGGESTION_DOMAINS.get(suggestion.type)
    if domain is None:
        raise ValueError(f"Unknown health extraction type: {suggestion.type}")

    parsed = suggestion.parsed_data or {}
    if parsed.get("domain") != domain:
        raise ValueError("Health extraction domain does not match its type")
    values = {
        key: parsed[key]
        for key in (
            "issue_name",
            "category",
            "start_date",
            "end_date",
            "time_of_day",
            "duration_text",
            "severity",
            "body_area",
            "impact",
            "accompanying",
            "user_context",
            "things_tried",
            "reported_response",
            "note",
        )
        if parsed.get(key) is not None
    }
    values.update(domain=domain, start_date=parsed.get("start_date") or source_date)
    return HealthOccurrenceCreate(**values)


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
    if suggestion.status != "pending":
        raise HealthSuggestionAlreadyResolvedError(suggestion.status)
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

    values = request.model_dump(exclude_none=True)
    values["category"] = request.category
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
        source_excerpt=(suggestion.parsed_data or {}).get("source_excerpt"),
    )
    suggestion.status = "approved"
    suggestion.resolved_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.health)
    return occurrence


async def materialize_health_extracted_item(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> HealthOccurrence:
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
        raise ValueError("Health extraction must come from a journal entry")

    parsed = suggestion.parsed_data or {}
    payload = validate_health_extracted_item(suggestion, source.date)
    _, occurrence = await create_occurrence(
        db,
        user_id,
        payload,
        source_type="journal",
        source_journal_id=source.id,
        source_excerpt=parsed.get("source_excerpt"),
    )
    return occurrence
