import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import (
    get_current_user,
    get_current_user_allow_password_change,
)
from app.core.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    UpdateProfileRequest,
    UserResponse,
)
from app.core.auth.service import (
    PASSWORD_CHANGE_SCOPE,
    change_user_password,
    create_token,
    create_user,
    get_user_by_email,
    request_password_reset,
    verify_password,
)
from app.core.db import get_db
from app.core.email import send_email
from app.core.models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

FORGOT_PASSWORD_DETAIL = "If that email is registered, a temporary password is on its way."
TEMPORARY_PASSWORD_SUBJECT = "Your Jarvis temporary password"


def build_temporary_password_email(name: str, temp_password: str) -> tuple[str, str]:
    """The emailed message: greet, hand over the temp password, say what to do next."""
    lines = [
        f"Hi {name},",
        "",
        "We received a request to reset your Jarvis password.",
        f"Your temporary password is: {temp_password}",
        "",
        "Sign in with this temporary password and pick a new password when prompted.",
    ]
    if settings.frontend_origin:
        lines += ["", f"Sign in: {settings.frontend_origin.rstrip('/')}/login"]
    lines += [
        "",
        "If you did not request this, someone may have tried to reset your password —",
        "sign in with this temporary password and change it immediately.",
        "",
        "— Jarvis",
    ]
    return TEMPORARY_PASSWORD_SUBJECT, "\n".join(lines)


@router.post("/register", response_model=AuthResponse)
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await get_user_by_email(db, req.email)
    if existing:
        logger.info("Registration rejected: duplicate email=%s", req.email)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered"
        )
    user = await create_user(db, req.email, req.password, req.name)
    token = create_token(user.id)
    logger.info("User registered email=%s id=%s", req.email, user.id)
    return AuthResponse(token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await get_user_by_email(db, req.email)
    if not user or not verify_password(req.password, user.password_hash):
        logger.warning("Login failed email=%s", req.email)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if user.must_change_password:
        # Temporary-password login: only the forced-change endpoints accept this.
        token = create_token(
            user.id,
            scope=PASSWORD_CHANGE_SCOPE,
            expiry_minutes=settings.password_change_token_expiry_minutes,
        )
        logger.info("User logged in with temporary password email=%s id=%s", req.email, user.id)
    else:
        token = create_token(user.id)
        logger.info("User logged in email=%s id=%s", req.email, user.id)
    return AuthResponse(token=token, user=UserResponse.model_validate(user))


@router.post("/forgot-password")
async def forgot_password(
    req: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Email a temporary password. Always the same 200 response — hit or miss."""
    reset = await request_password_reset(db, req.email)
    if reset is None:
        logger.info("Password reset request ignored email=%s", req.email)
    else:
        user, temp_password = reset
        subject, body = build_temporary_password_email(user.name, temp_password)
        background_tasks.add_task(send_email, user.email, subject, body)
        logger.info("Password reset issued email=%s id=%s", user.email, user.id)
    return {"detail": FORGOT_PASSWORD_DETAIL}


@router.post("/change-password", response_model=AuthResponse)
async def change_password(
    req: ChangePasswordRequest,
    current_user: User = Depends(get_current_user_allow_password_change),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(req.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect"
        )
    await change_user_password(db, current_user, req.new_password)
    token = create_token(current_user.id)
    logger.info("Password changed user=%s", current_user.id)
    return AuthResponse(token=token, user=UserResponse.model_validate(current_user))


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user_allow_password_change)):
    # The one read the forced-change screen makes; scoped tokens are allowed here.
    return UserResponse.model_validate(current_user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    req: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if key == "preferences" and value is not None:
            merged = {**(current_user.preferences or {}), **value}
            setattr(current_user, key, merged)
        else:
            setattr(current_user, key, value)
    await db.flush()
    return UserResponse.model_validate(current_user)
