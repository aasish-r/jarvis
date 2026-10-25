import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.service import (
    PASSWORD_CHANGE_SCOPE,
    as_utc,
    decode_token,
    get_user_by_id,
)
from app.core.db import get_db
from app.core.models import User

logger = logging.getLogger(__name__)

security = HTTPBearer()

# 403, not 401: the SPA logs out and redirects on 401, which would hide the
# forced password-change screen the scoped token exists to power.
PASSWORD_CHANGE_REQUIRED_DETAIL = "Password change required"


def _require_password_change_scope_not_used(scope: str | None) -> None:
    if scope == PASSWORD_CHANGE_SCOPE:
        logger.info("Auth rejected: password-change-scoped token used on a normal route")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=PASSWORD_CHANGE_REQUIRED_DETAIL
        )


async def resolve_user_from_jwt(
    db: AsyncSession, raw_token: str
) -> tuple[User | None, str, str | None]:
    """Resolve a raw bearer token to ``(User | None, detail, token_scope)``.

    One JWT verification path shared by the auth dependencies (ADR-0029). The
    warning log lines are the ones ``get_current_user`` has always emitted.
    ``detail`` is empty on success; ``token_scope`` is ``None`` for an ordinary
    token and ``PASSWORD_CHANGE_SCOPE`` for a forced-change token.
    """
    token_data = decode_token(raw_token)
    if token_data is None:
        logger.warning("Auth failed: invalid token")
        return None, "Invalid token", None
    user = await get_user_by_id(db, token_data["sub"])
    if user is None:
        logger.warning("Auth failed: user not found id=%s", token_data["sub"])
        return None, "User not found", None
    if (
        user.password_changed_at
        and token_data.get("iat")
        and token_data["iat"] < int(as_utc(user.password_changed_at).timestamp())
    ):
        logger.warning("Auth failed: token issued before password change user=%s", user.id)
        return None, "Password changed, please log in again", None
    return user, "", token_data.get("scope")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """The ordinary auth dependency: a password-change-scoped token is rejected."""
    user, detail, scope = await resolve_user_from_jwt(db, credentials.credentials)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)
    _require_password_change_scope_not_used(scope)
    return user


async def get_current_user_allow_password_change(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Accept an ordinary token or a password-change-scoped one.

    Used only by ``GET /api/auth/me`` and ``POST /api/auth/change-password``,
    the two routes the forced-change screen needs.
    """
    user, detail, _scope = await resolve_user_from_jwt(db, credentials.credentials)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)
    return user


async def get_user_from_jwt_or_device(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Accept a user JWT **or** a paired wellbeing device token (ADR-0029).

    A well-formed, unexpired JWT always takes the JWT path and its specific
    errors are preserved (``User not found`` / ``Password changed, please log in
    again``); a device token is only tried when the credential is not a valid
    JWT (different signature, expired, or not a JWT at all). Device failures
    return a generic ``"Invalid token"`` so the response does not reveal which
    credential type was attempted; the reason is logged by ``authenticate_device``.

    This is the single combined-credential verifier shared by the Conversation
    API (``get_conversation_user``) and the journal write route (#146), so the
    device-token checks cannot drift and neither domain imports the other.
    """
    if decode_token(credentials.credentials) is not None:
        # A valid JWT: behave exactly like get_current_user; never fall back.
        user, detail, scope = await resolve_user_from_jwt(db, credentials.credentials)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)
        _require_password_change_scope_not_used(scope)
        return user

    # Not a valid JWT -> try a paired device token. Imported lazily so this
    # core module does not pull in the wellbeing model at import time.
    from app.domains.wellbeing.auth import DeviceAuthError, authenticate_device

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

    logger.info("Auth via device user=%s device=%s", user.id, device.id)
    return user
