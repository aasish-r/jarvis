import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    UpdateProfileRequest,
    UserResponse,
)
from app.core.auth.service import (
    change_user_password,
    create_token,
    create_user,
    get_user_by_email,
    verify_password,
)
from app.core.db import get_db
from app.core.models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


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
    token = create_token(user.id)
    logger.info("User logged in email=%s id=%s", req.email, user.id)
    return AuthResponse(token=token, user=UserResponse.model_validate(user))


@router.post("/change-password", response_model=AuthResponse)
async def change_password(
    req: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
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
async def me(current_user: User = Depends(get_current_user)):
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
