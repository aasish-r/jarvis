"""Silent focus-window push (#557): a web-started/finished focus session wakes the phone."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.domains.notifications import dispatch
from app.domains.notifications.models import Notification, NotificationChannel
from app.domains.planner import service as planner
from app.domains.settings.service import get_or_create


async def _channels(db, user_id: str, *, fcm: bool = True, web: bool = True) -> None:
    if fcm:
        db.add(NotificationChannel(user_id=user_id, kind="fcm", token="fcm-token"))
    if web:
        db.add(NotificationChannel(user_id=user_id, kind="web_push", token="{}"))
    await db.flush()


async def _dispatch(db):
    with (
        patch.object(dispatch.fcm, "send", AsyncMock()) as fcm_send,
        patch.object(dispatch.web_push, "send", AsyncMock()) as web_send,
    ):
        await dispatch.dispatch_due(db)
    return fcm_send, web_send


async def _rows(db, user_id: str) -> list[Notification]:
    result = await db.execute(
        select(Notification).where(
            Notification.user_id == user_id, Notification.kind == "focus_window"
        )
    )
    return list(result.scalars().all())


@pytest.mark.asyncio
async def test_start_sends_to_fcm_only(db, sample_user):
    await _channels(db, sample_user.id)
    block, created = await planner.start_focus_session(db, sample_user.id)
    assert created

    fcm_send, web_send = await _dispatch(db)

    fcm_send.assert_awaited_once()
    assert fcm_send.await_args.kwargs["kind"] == "focus_window"
    assert fcm_send.await_args.kwargs["ref_id"] == block.id
    web_send.assert_not_awaited()
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "sent"


@pytest.mark.asyncio
async def test_resume_sends_nothing_new_and_finish_sends_again(db, sample_user):
    await _channels(db, sample_user.id)
    block, _ = await planner.start_focus_session(db, sample_user.id)
    await _dispatch(db)

    resumed, created = await planner.start_focus_session(db, sample_user.id)
    assert not created and resumed.id == block.id
    fcm_send, _ = await _dispatch(db)
    fcm_send.assert_not_awaited()

    await planner.finish_focus_session(db, sample_user.id, block)
    fcm_send, web_send = await _dispatch(db)
    fcm_send.assert_awaited_once()
    web_send.assert_not_awaited()
    assert len(await _rows(db, sample_user.id)) == 1


@pytest.mark.asyncio
async def test_push_level_one_still_sends(db, sample_user):
    user_settings = await get_or_create(db, sample_user.id)
    user_settings.push_level = 1
    await db.flush()
    await _channels(db, sample_user.id)
    await planner.start_focus_session(db, sample_user.id)

    fcm_send, _ = await _dispatch(db)

    fcm_send.assert_awaited_once()


@pytest.mark.asyncio
async def test_web_push_only_user_has_no_failed_row(db, sample_user):
    await _channels(db, sample_user.id, fcm=False)
    await planner.start_focus_session(db, sample_user.id)

    fcm_send, web_send = await _dispatch(db)

    fcm_send.assert_not_awaited()
    web_send.assert_not_awaited()
    (row,) = await _rows(db, sample_user.id)
    assert row.status != "failed"
    assert row.status != "pending"


@pytest.mark.asyncio
async def test_focus_window_is_not_an_inbox_item(db, sample_user):
    from app.domains.notifications.service import list_inbox

    await planner.start_focus_session(db, sample_user.id)
    assert await list_inbox(db, sample_user.id) == []
