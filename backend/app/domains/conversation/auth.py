"""Conversation auth: a user JWT OR a paired device token, resolving to one User.

Per ADR-0029 the Conversation API accepts either credential. A well-formed,
unexpired JWT always takes the JWT path and its specific errors are preserved
(``User not found`` / ``Password changed, please log in again``); the device
token is only tried when the credential is not a valid JWT (different
signature, expired, or not a JWT at all).

Device failures return a generic ``"Invalid token"`` so the response does not
reveal which credential type was attempted; the reason is logged by
``authenticate_device``.
"""

from __future__ import annotations

import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import resolve_user_from_jwt, security
from app.core.auth.service import decode_token, get_user_by_id
from app.core.db import get_db
from app.core.models import User
from app.domains.wellbeing.auth import DeviceAuthError, authenticate_device

logger = logging.getLogger(__name__)


async def get_conversation_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    if decode_token(credentials.credentials) is not None:
        # A valid JWT: behave exactly like get_current_user; never fall back.
        user, detail = await resolve_user_from_jwt(db, credentials.credentials)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)
        return user

    # Not a valid JWT -> try a paired device token.
    try:
        device = await authenticate_device(db, credentials.credentials)
    except DeviceAuthError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        ) from None

    user = await get_user_by_id(db, device.user_id)
    if user is None:
        logger.warning("Auth failed: device user not found device=%s", device.id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    logger.info("Conversation auth via device user=%s device=%s", user.id, device.id)
    return user
