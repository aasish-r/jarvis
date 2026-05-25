import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.service import decode_token, get_user_by_id
from app.core.db import get_db
from app.core.models import User

logger = logging.getLogger(__name__)

security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    token_data = decode_token(credentials.credentials)
    if token_data is None:
        logger.warning("Auth failed: invalid token")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = await get_user_by_id(db, token_data["sub"])
    if user is None:
        logger.warning("Auth failed: user not found id=%s", token_data["sub"])
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if (
        user.password_changed_at
        and token_data.get("iat")
        and token_data["iat"] < int(user.password_changed_at.timestamp())
    ):
        logger.warning("Auth failed: token issued before password change user=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Password changed, please log in again",
        )
    return user
