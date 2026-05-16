import logging
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem
from app.config import settings as app_settings
from app.core.inputs.service import create_input_source
from app.domains.goals.service import list_goals
from app.domains.journal.service import append_entry
from app.domains.suggestions.service import MATERIALIZE_MAP

logger = logging.getLogger(__name__)


def _format_confirmation(item: ExtractedItem) -> str:
    lines = [f"✓ <b>{item.type.title()} logged</b>\n"]
    for key, value in (item.parsed_data or {}).items():
        if value is not None and value != "" and value != [] and key != "ai_reasoning":
            label = key.replace("_", " ").title()
            lines.append(f"<b>{label}</b>  {value}")
    return "\n".join(lines)


async def process_message(
    db: AsyncSession,
    user_id: str,
    text: str,
    message_id: int,
    chat_id: str,
) -> dict:
    today = date.today()

    # Save InputSource
    input_source = await create_input_source(
        db,
        user_id,
        {
            "type": "telegram",
            "content": text,
            "date": today,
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
            text, goals=goals_context, today=today, db=db, user_id=user_id
        )
    except Exception:
        logger.error("Extraction failed for telegram message user=%s", user_id, exc_info=True)
        await append_entry(db, user_id, today, text)
        return {"committed": 0, "journal_appended": True, "items": [], "error": True}

    if not extraction.items:
        await append_entry(db, user_id, today, text)
        return {"committed": 0, "journal_appended": True, "items": []}

    # Auto-commit each extracted item via materializers
    from app.domains.suggestions.service import materialize_task_action_high_conf

    committed_items = []
    pending_actions_to_send: list[dict] = []
    for item in extraction.items:
        # Special-case: task_action gets dispatched directly or staged for disambiguation.
        if item.type == "task_action":
            from app.domains.suggestions.models import Suggestion

            pseudo = Suggestion(
                user_id=user_id,
                input_source_id=input_source.id,
                type="task_action",
                body_text=item.body_text,
                parsed_data=item.parsed_data or {},
                status="approved",
            )
            db.add(pseudo)
            await db.flush()

            dispatched = await materialize_task_action_high_conf(db, user_id, pseudo)
            if dispatched:
                from app.domains.tasks.service import get_task as _get_task
                from app.domains.telegram.action_messages import format_action_confirmation

                target_id = (item.parsed_data or {}).get("target_task_id")
                task = await _get_task(db, user_id, target_id) if target_id else None
                detail = {
                    "action": (item.parsed_data or {}).get("action"),
                    "title": task.title if task else "task",
                    **{k: v for k, v in (item.parsed_data or {}).items() if v is not None},
                }
                committed_items.append(
                    {
                        "type": "task_action",
                        "body_text": item.body_text,
                        "parsed_data": item.parsed_data,
                        "confirmation": format_action_confirmation(detail),
                        "record_id": target_id,
                    }
                )
            else:
                # Need disambiguation — gather candidate titles for the keyboard
                from sqlalchemy import select

                from app.domains.tasks.models import Task
                from app.domains.telegram.inbound_disambiguation import stage_pending_action

                candidate_ids = (item.parsed_data or {}).get("candidate_task_ids") or []
                titles: dict[str, str] = {}
                if candidate_ids:
                    rows = (
                        (
                            await db.execute(
                                select(Task).where(
                                    Task.id.in_(candidate_ids), Task.user_id == user_id
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    titles = {r.id: r.title for r in rows}
                pending = await stage_pending_action(
                    db,
                    user_id=user_id,
                    suggestion=pseudo,
                    chat_id=chat_id,
                    telegram_message_id=message_id,
                    candidate_titles=titles,
                    staged_attachment_ids=[],
                )
                pending_actions_to_send.append(pending)
            continue

        table_name, materialize_fn = MATERIALIZE_MAP.get(item.type, (None, None))
        if materialize_fn is None:
            logger.warning("Unknown extraction type=%s, skipping", item.type)
            continue
        # MATERIALIZE_MAP currently contains a few string sentinels (e.g.
        # "_async_fitness", "_async_meal", "_async_weight") that approve_suggestion
        # dispatches by name. The inbound auto-commit path does not know how to
        # invoke those, so skip non-callable handlers defensively. This also
        # prevents a TypeError if MATERIALIZE_MAP grows new string entries.
        if not callable(materialize_fn):
            logger.warning(
                "Materializer for type=%s is not callable (handler=%r); skipping",
                item.type,
                materialize_fn,
            )
            continue

        from app.domains.suggestions.models import Suggestion

        pseudo_suggestion = Suggestion(
            user_id=user_id,
            input_source_id=input_source.id,
            type=item.type,
            body_text=item.body_text,
            parsed_data=item.parsed_data or {},
            goal_id=item.goal_id,
            status="approved",
        )
        db.add(pseudo_suggestion)
        await db.flush()

        materialize_result = materialize_fn(db, user_id, pseudo_suggestion)
        # Some materializers are async — await if needed.
        if hasattr(materialize_result, "__await__"):
            materialize_result = await materialize_result
        record_id = None
        if materialize_result is not None and hasattr(materialize_result, "id"):
            await db.flush()
            record_id = materialize_result.id
        committed_items.append(
            {
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
                "confirmation": _format_confirmation(item),
                "record_id": record_id,
            }
        )

    await db.flush()
    logger.info(
        "Telegram inbound processed user=%s committed=%d pending_actions=%d",
        user_id,
        len(committed_items),
        len(pending_actions_to_send),
    )

    return {
        "committed": len(committed_items),
        "journal_appended": False,
        "items": committed_items,
        "pending_actions": pending_actions_to_send,
    }
