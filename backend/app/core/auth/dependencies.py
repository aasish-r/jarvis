import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.service import decode_token, get_user_by_id
from app.core.db import get_db
from app.core.models import User

logger = logging.getLogger(__name__)

security = HTTPBearer()


async def resolve_user_from_jwt(db: AsyncSession, raw_token: str) -> tuple[User | None, str]:
    """Resolve a raw bearer token to a User, or return ``(None, detail)``.

    One JWT verification path shared by ``get_current_user`` and the
    Conversation API's combined dependency (ADR-0029). The warning log lines
    are the ones ``get_current_user`` has always emitted.
    """
    token_data = decode_token(raw_token)
    if token_data is None:
        logger.warning("Auth failed: invalid token")
        return None, "Invalid token"
    user = await get_user_by_id(db, token_data["sub"])
    if user is None:
        logger.warning("Auth failed: user not found id=%s", token_data["sub"])
        return None, "User not found"
    if (
        user.password_changed_at
        and token_data.get("iat")
        and token_data["iat"] < int(user.password_changed_at.timestamp())
    ):
        logger.warning("Auth failed: token issued before password change user=%s", user.id)
        return None, "Password changed, please log in again"
    return user, ""


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    user, detail = await resolve_user_from_jwt(db, credentials.credentials)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)
    return user
