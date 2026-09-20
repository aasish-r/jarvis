from sqlalchemy.ext.asyncio import AsyncSession

from app.core.owner_scoped import OwnerScopedResource
from app.domains.audit.models import AiAuditLog

audit_logs = OwnerScopedResource(AiAuditLog, label="Audit log")


async def list_audit_logs(
    db: AsyncSession, user_id: str, action_type: str | None = None
) -> list[AiAuditLog]:
    where = AiAuditLog.action_type == action_type if action_type else None
    return await audit_logs.list(db, user_id, where=where)
