import logging
import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.domains.health.models import HealthIssue
from app.domains.health.schemas import HealthIssueMatchDecision, HealthQuickAddExtraction

logger = logging.getLogger(__name__)

_ONGOING_DAY_DURATION = re.compile(r"^(?:since|for)\s+(\d+)\s+(day|week)s?$", re.I)


def resolve_relative_duration(
    extracted: HealthQuickAddExtraction, *, observed_on: date
) -> HealthQuickAddExtraction:
    """Store ongoing day-scale durations as their actual start date."""
    if extracted.start_date or extracted.end_date or not extracted.duration_text:
        return extracted
    match = _ONGOING_DAY_DURATION.match(extracted.duration_text.strip())
    if not match:
        return extracted
    count, unit = match.groups()
    days = int(count) * (7 if unit.lower() == "week" else 1)
    return extracted.model_copy(
        update={"start_date": observed_on - timedelta(days=days), "duration_text": None}
    )


async def assess_health_similarity(
    db: AsyncSession,
    user_id: str,
    domain: str,
    issue_name: str,
    *,
    llm: LLMClient | None = None,
) -> HealthIssueMatchDecision:
    candidates = (
        (
            await db.execute(
                select(HealthIssue).where(
                    HealthIssue.user_id == user_id,
                    HealthIssue.domain == domain,
                    HealthIssue.merged_into_id.is_(None),
                    HealthIssue.status == "open",
                    HealthIssue.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    if not candidates:
        return HealthIssueMatchDecision(action="separate")
    prompt = (
        "Decide whether the new health issue is the same underlying issue as one candidate. "
        "Return auto_merge only when clearly the same, review when plausibly the same, "
        "otherwise separate. Return JSON with action and candidate_issue_id.\n\n"
        f"New issue: {issue_name}\nCandidates: "
        + ", ".join(f"{item.id}: {item.display_name}" for item in candidates)
    )
    llm = llm or get_llm_client(model=settings.simple_model)
    try:
        result = await llm.complete(prompt, response_model=HealthIssueMatchDecision, temperature=0)
    except Exception:
        logger.exception("Health issue similarity check failed")
        return HealthIssueMatchDecision(action="separate")
    candidate_ids = {item.id for item in candidates}
    if result.action != "separate" and result.candidate_issue_id not in candidate_ids:
        return HealthIssueMatchDecision(action="separate")
    return result


async def extract_health_quick_add(
    domain: str, text: str, *, observed_on: date, llm: LLMClient | None = None
) -> HealthQuickAddExtraction:
    prompt = (
        "Extract the patient's stated health observation into JSON. Use a concise issue_name, "
        "and populate body_area, time_of_day, duration_text, severity, impact, accompanying, "
        "user_context, things_tried, reported_response, note, start_date, end_date, and category "
        "only when explicitly stated. Leave unstated fields null. Never diagnose, infer a cause, "
        "recommend treatment, or add medical terminology. Today is "
        f"{observed_on.isoformat()}. Resolve relative day or week durations such as 'since 2 days' "
        "to start_date and leave duration_text null; use duration_text only for intervals dates "
        "cannot express, such as hours or minutes.\n\n"
        f"Domain: {domain}\nObservation: {text}"
    )
    llm = llm or get_llm_client(model=settings.simple_model)
    try:
        extracted = await llm.complete(
            prompt, response_model=HealthQuickAddExtraction, temperature=0
        )
        return resolve_relative_duration(extracted, observed_on=observed_on)
    except Exception:
        logger.exception("Health quick-add extraction failed")
        return HealthQuickAddExtraction(issue_name=text)
