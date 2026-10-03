"""Device-token auth dependency for the wellbeing extension data plane.

The raw token issued at /exchange has shape: ``f"{device_id}.{secret}"``.

We parse the device_id prefix to find the candidate row, then bcrypt-verify
the secret part against ``token_hash``. Soft-deleted devices (revoked_at not
null) fail auth.

``authenticate_device`` is the single non-raising verification path shared by
``get_device_from_token`` (wellbeing, health-connect, planner, notifications)
and the Conversation API's device-token fallback (ADR-0029), so the checks
cannot drift between callers.
"""

from __future__ import annotations

import logging

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.domains.wellbeing.models import WellbeingDevice

logger = logging.getLogger(__name__)

device_security = HTTPBearer()


class DeviceAuthError(Exception):
    """A device token failed verification; ``detail`` is the auth reason."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


def _split_token(raw: str) -> tuple[str, str] | None:
    if "." not in raw:
        return None
    device_id, secret = raw.split(".", 1)
    if not device_id or not secret:
        return None
    return device_id, secret


async def authenticate_device(db: AsyncSession, raw_token: str) -> WellbeingDevice:
    """Resolve a raw ``device_id.secret`` token to its device, or raise.

    Raises ``DeviceAuthError`` (never an HTTPException) so callers can map the
    failure to whatever shape their surface needs.
    """
    parts = _split_token(raw_token)
    if parts is None:
        logger.info("Wellbeing device-token auth failed: malformed token")
        raise DeviceAuthError("Invalid device token")

    device_id, secret = parts
    result = await db.execute(select(WellbeingDevice).where(WellbeingDevice.id == device_id))
    device = result.scalar_one_or_none()

    if device is None:
        logger.info("Wellbeing device-token auth failed: device_id not found")
        raise DeviceAuthError("Invalid device token")

    if device.revoked_at is not None:
        logger.info("Wellbeing device-token auth failed: device revoked id=%s", device.id)
        raise DeviceAuthError("Device revoked")

    try:
        ok = bcrypt.checkpw(secret.encode("utf-8"), device.token_hash.encode("utf-8"))
    except ValueError:
        ok = False
    if not ok:
        logger.info("Wellbeing device-token auth failed: bcrypt mismatch device_id=%s", device.id)
        raise DeviceAuthError("Invalid device token")

    return device


async def get_device_from_token(
    credentials: HTTPAuthorizationCredentials = Depends(device_security),
    db: AsyncSession = Depends(get_db),
) -> WellbeingDevice:
    try:
        return await authenticate_device(db, credentials.credentials)
    except DeviceAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=exc.detail) from None
