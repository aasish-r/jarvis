from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.notifications.schemas import (
    EnrollChannelIn,
    NotificationChannelOut,
    VapidPublicKeyOut,
)
from app.domains.notifications.service import enroll_channel, list_channels, remove_channel

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.post("/enroll", response_model=NotificationChannelOut)
async def enroll_route(
    req: EnrollChannelIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    channel = await enroll_channel(
        db,
        current_user.id,
        kind=req.kind,
        token=req.token,
        platform=req.platform,
    )
    return NotificationChannelOut.model_validate(channel)


@router.get("/channels", response_model=list[NotificationChannelOut])
async def list_channels_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    channels = await list_channels(db, current_user.id)
    return [NotificationChannelOut.model_validate(channel) for channel in channels]


@router.delete("/channels/{channel_id}")
async def delete_channel_route(
    channel_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await remove_channel(db, current_user.id, channel_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")
    return {"ok": True}


@router.get("/vapid-public-key", response_model=VapidPublicKeyOut)
async def vapid_public_key_route(
    current_user: User = Depends(get_current_user),
):
    return VapidPublicKeyOut(public_key=settings.vapid_public_key)
