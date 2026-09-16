from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.notifications.schemas import (
    EnrollChannelIn,
    InAppNotification,
    NotificationChannelOut,
    VapidPublicKeyOut,
)
from app.domains.notifications.service import (
    dismiss,
    enroll_channel,
    list_channels,
    list_inbox,
    mark_read,
    remove_channel,
)
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _inbox_item(notification) -> InAppNotification:
    return InAppNotification(
        id=notification.id,
        kind=notification.kind,
        title=notification.payload["title"],
        body=notification.payload["body"],
        deep_link=notification.deep_link,
        created_at=notification.created_at,
        read_at=notification.read_at,
    )


@router.get("/inbox", response_model=list[InAppNotification])
async def inbox_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return [_inbox_item(notification) for notification in await list_inbox(db, current_user.id)]


@router.post("/{notification_id}/read", response_model=InAppNotification)
async def mark_read_route(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    notification = await mark_read(db, current_user.id, notification_id)
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    await db.commit()
    return _inbox_item(notification)


@router.post("/{notification_id}/dismiss", response_model=InAppNotification)
async def dismiss_route(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    notification = await dismiss(db, current_user.id, notification_id)
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    await db.commit()
    return _inbox_item(notification)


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
    await db.commit()
    return NotificationChannelOut.model_validate(channel)


@router.post("/device/enroll", response_model=NotificationChannelOut)
async def device_enroll_route(
    req: EnrollChannelIn,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    if req.kind != "fcm":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Device enrollment supports FCM only",
        )
    channel = await enroll_channel(
        db,
        device.user_id,
        kind=req.kind,
        token=req.token,
        platform=req.platform,
    )
    await db.commit()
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
    await db.commit()
    return {"ok": True}


@router.get("/vapid-public-key", response_model=VapidPublicKeyOut)
async def vapid_public_key_route(
    current_user: User = Depends(get_current_user),
):
    return VapidPublicKeyOut(public_key=settings.vapid_public_key)
