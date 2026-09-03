import logging
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.enrich import enrich_meal_extractions
from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem
from app.config import settings as app_settings
from app.core.inputs.service import create_input_source, find_telegram_input_source
from app.core.time import _user_tz
from app.core.time import today as user_today
from app.domains.goals.service import list_goals
from app.domains.journal.service import append_entry
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import materialize_or_stage_extracted_item
from app.domains.tasks.service import get_task as _get_task
from app.domains.telegram.action_messages import format_action_confirmation

logger = logging.getLogger(__name__)


# Wording mirrors the matter-of-fact tone of outbound_messages.py — the user
# reads this in their chat the moment a low-quality meal is staged.
LOW_QUALITY_MEAL_NUDGE = (
    "✓ Logged — but I couldn't confidently estimate calories for this meal. "
    "Approve or edit it in the bell when you have a moment."
)


def _format_confirmation(item: ExtractedItem) -> str:
    lines = [f"✓ <b>{item.type.title()} logged</b>\n"]
    for key, value in (item.parsed_data or {}).items():
        if value is not None and value != "" and value != [] and key != "ai_reasoning":
            label = key.replace("_", " ").title()
            lines.append(f"<b>{label}</b>  {value}")
    return "\n".join(lines)


async def resolve_message_date(
    db: AsyncSession, user_id: str, message_timestamp: int | None = None
) -> date:
    if message_timestamp is None:
        return await user_today(db, user_id)
    tz = await _user_tz(db, user_id)
    return datetime.fromtimestamp(message_timestamp, UTC).astimezone(tz).date()


async def process_message(
    db: AsyncSession,
    user_id: str,
    text: str,
    message_id: int,
    chat_id: str,
    message_timestamp: int | None = None,
) -> dict:
    resolved_date = await resolve_message_date(db, user_id, message_timestamp)

    # Idempotency: Telegram retries webhooks (every few seconds) when the first
    # attempt 5xx's. Without this short-circuit, a partially-committed first
    # attempt + a successful retry produces duplicate Suggestions / NutritionLogs.
    # Match on (chat_id, telegram_message_id) — Telegram's identifier — not
    # InputSource.id (we generate that locally and it differs between attempts).
    existing_source = await find_telegram_input_source(db, user_id, chat_id, message_id)
    if existing_source is not None:
        logger.info(
            "Telegram message already processed user=%s chat=%s msg=%s "
            "input_source=%s — skipping duplicate delivery",
            user_id,
            chat_id,
            message_id,
            existing_source.id,
        )
        return {
            "committed": 0,
            "journal_appended": False,
            "items": [],
            "duplicate": True,
        }

    # Save InputSource
    input_source = await create_input_source(
        db,
        user_id,
        {
            "type": "telegram",
            "content": text,
            "date": resolved_date,
            "metadata": {"telegram_message_id": message_id, "chat_id": chat_id},
        },
    )

    # Run extraction
    llm = LiteLLMClient(model=app_settings.extraction_model, api_key=app_settings.llm_api_key)
    engine = ExtractionEngine(llm)

    goals = await list_goals(db, user_id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]

    try:
        extraction = await engine.run(
            text, goals=goals_context, today=resolved_date, db=db, user_id=user_id
        )
    except Exception:
        # Extraction raised (typically an LLM timeout / 5xx after retry). Keep
        # the user's words in the journal as a fail-safe so nothing is lost,
        # but signal `error=True` so the router tells the user we couldn't
        # auto-process it. Without this signal the user sees the same "Noted ✓"
        # they'd see for a successful log and won't know their meal/task wasn't
        # captured.
        logger.error("Extraction failed for telegram message user=%s", user_id, exc_info=True)
        await append_entry(db, user_id, resolved_date, text)
        return {"committed": 0, "journal_appended": True, "items": [], "error": True}

    if not extraction.items:
        await append_entry(db, user_id, resolved_date, text)
        return {"committed": 0, "journal_appended": True, "items": []}

    # Enrich meals (resolve ingredients via FoodLookup → kcal/macros). This is
    # what the fitness-page suggestion path does, and it's what makes the
    # quality gate below meaningful. Without enrichment, total_kcal is absent
    # and we'd never detect "all ingredients unresolved → 0 kcal".
    meal_items = [it for it in extraction.items if it.type == "meal"]
    if meal_items:
        try:
            await enrich_meal_extractions(
                db,
                user_id,
                meal_items,
                llm=llm,
                usda_api_key=getattr(app_settings, "usda_api_key", "") or "",
            )
        except Exception:
            logger.warning(
                "Meal enrichment failed user=%s — continuing with extracted meal data",
                user_id,
                exc_info=True,
            )

    # Apply the shared confidence decision after source enrichment and idempotency.
    committed_items = []
    pending_suggestions_created: list[Suggestion] = []
    for item in extraction.items:
        outcome = await materialize_or_stage_extracted_item(db, user_id, item, input_source.id)
        if outcome.suggestion:
            pending_suggestions_created.append(outcome.suggestion)
            continue

        record_id = outcome.record_summary["id"] if outcome.record_summary else None
        if item.type == "task_action":
            target_id = (item.parsed_data or {}).get("target_task_id")
            task = await _get_task(db, user_id, target_id) if target_id else None
            detail = {
                "action": (item.parsed_data or {}).get("action"),
                "title": task.title if task else "task",
                **{k: v for k, v in (item.parsed_data or {}).items() if v is not None},
            }
            confirmation = format_action_confirmation(detail)
        else:
            confirmation = _format_confirmation(item)
        committed_items.append(
            {
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
                "confirmation": confirmation,
                "record_id": record_id,
            }
        )

    await db.flush()
    logger.info(
        "Telegram inbound processed user=%s committed=%d pending_actions=%d pending_suggestions=%d",
        user_id,
        len(committed_items),
        0,
        len(pending_suggestions_created),
    )

    return {
        "committed": len(committed_items),
        "journal_appended": False,
        "items": committed_items,
        "pending_actions": [],
        "pending_suggestions": [
            {
                "id": s.id,
                "type": s.type,
                "body_text": s.body_text,
                "nudge_text": LOW_QUALITY_MEAL_NUDGE if s.type == "meal" else None,
            }
            for s in pending_suggestions_created
        ],
    }
