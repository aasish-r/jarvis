from datetime import datetime, timedelta

import pytest

from app.domains.planner.models import TimeBlock
from app.domains.planner.service import sweep_auto_missed


async def _block(db, user, *, starts_at, ends_at, status="planned", block_type="focus"):
    block = TimeBlock(
        user_id=user.id,
        title="x",
        block_type=block_type,
        source="manual",
        starts_at=starts_at,
        ends_at=ends_at,
        status=status,
    )
    db.add(block)
    await db.flush()
    return block


@pytest.mark.asyncio
async def test_sweep_flips_stale_planned_to_missed(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    block = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert block.status == "missed"
    assert flipped == 1


@pytest.mark.asyncio
async def test_sweep_respects_grace_window(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    block = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=2, minutes=30),
        ends_at=now - timedelta(minutes=60),
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert block.status == "planned"
    assert flipped == 0


@pytest.mark.asyncio
async def test_sweep_ignores_break_blocks(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    block = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
        block_type="break",
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert block.status == "planned"
    assert flipped == 0


@pytest.mark.asyncio
async def test_sweep_ignores_already_resolved(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    block = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
        status="done",
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert block.status == "done"
    assert flipped == 0
