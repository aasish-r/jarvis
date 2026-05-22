"""Device-token auth dependency for the wellbeing extension data plane.

The raw token issued at /exchange has shape: ``f"{device_id}.{secret}"``.

We parse the device_id prefix to find the candidate row, then bcrypt-verify
the secret part against ``token_hash``. Soft-deleted devices (revoked_at not
null) fail auth.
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


def _split_token(raw: str) -> tuple[str, str] | None:
    if "." not in raw:
        return None
    device_id, secret = raw.split(".", 1)
    if not device_id or not secret:
        return None
    return device_id, secret


async def get_device_from_token(
    credentials: HTTPAuthorizationCredentials = Depends(device_security),
    db: AsyncSession = Depends(get_db),
) -> WellbeingDevice:
    parts = _split_token(credentials.credentials)
    if parts is None:
        logger.info("Wellbeing device-token auth failed: malformed token")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid device token")

    device_id, secret = parts
    result = await db.execute(select(WellbeingDevice).where(WellbeingDevice.id == device_id))
    device = result.scalar_one_or_none()

    if device is None:
        logger.info("Wellbeing device-token auth failed: device_id not found")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid device token")

    if device.revoked_at is not None:
        logger.info("Wellbeing device-token auth failed: device revoked id=%s", device.id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device revoked")

    try:
        ok = bcrypt.checkpw(secret.encode("utf-8"), device.token_hash.encode("utf-8"))
    except ValueError:
        ok = False
    if not ok:
        logger.info("Wellbeing device-token auth failed: bcrypt mismatch device_id=%s", device.id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid device token")

    return device
