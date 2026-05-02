import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audit.models import AiAuditLog

logger = logging.getLogger(__name__)


async def log_llm_call(
    db: AsyncSession,
    user_id: str,
    action_type: str,
    input_summary: str,
    output_data: dict,
    model_used: str,
    source_id: str | None = None,
) -> None:
    log = AiAuditLog(
        user_id=user_id,
        source_id=source_id,
        action_type=action_type,
        input_summary=input_summary[:500],
        output_data=output_data,
        model_used=model_used,
    )
    db.add(log)
    await db.flush()
    logger.debug("Audit log saved action=%s model=%s user=%s", action_type, model_used, user_id)
