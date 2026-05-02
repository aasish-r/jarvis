import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.audit.schemas import AuditResponse
from app.domains.audit.service import get_audit_log, list_audit_logs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("", response_model=list[AuditResponse])
async def list_audit_logs_route(
    action_type: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.debug("List audit logs action_type=%s user=%s", action_type, current_user.id)
    logs = await list_audit_logs(db, current_user.id, action_type)
    return [AuditResponse.model_validate(log) for log in logs]


@router.get("/{log_id}", response_model=AuditResponse)
async def get_audit_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_audit_log(db, current_user.id, log_id)
    if not log:
        logger.info("Audit log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit log not found")
    return AuditResponse.model_validate(log)
