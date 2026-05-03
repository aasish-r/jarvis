import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audit.models import AiAuditLog

logger = logging.getLogger(__name__)


async def list_audit_logs(
    db: AsyncSession, user_id: str, action_type: str | None = None
) -> list[AiAuditLog]:
    query = select(AiAuditLog).where(AiAuditLog.user_id == user_id)
    if action_type:
        query = query.where(AiAuditLog.action_type == action_type)
    result = await db.execute(query)
    logs = list(result.scalars().all())
    logger.debug(
        "Listed audit logs user=%s action_type=%s count=%d", user_id, action_type, len(logs)
    )
    return logs


async def get_audit_log(db: AsyncSession, user_id: str, log_id: str) -> AiAuditLog | None:
    result = await db.execute(
        select(AiAuditLog).where(AiAuditLog.id == log_id, AiAuditLog.user_id == user_id)
    )
    return result.scalar_one_or_none()
