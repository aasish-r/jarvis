"""The auto-miss sweep is retired (#223): the gesture that ends an item resolves it.

Nothing writes a permanent ``missed`` row any more. A planned block whose end has
passed stays ``planned`` — the day surface derives "past and unplanned" at read
time — until the user ticks it done or cancels it dropped.
"""

from datetime import UTC, datetime, timedelta

from app.core.scheduler import register_jobs, scheduler
from app.domains.planner import service as planner_service
from app.domains.planner.models import TimeBlock


def test_the_sweep_function_and_its_constants_are_gone():
    assert not hasattr(planner_service, "sweep_auto_missed")
    assert not hasattr(planner_service, "AUTO_MISS_GRACE_MINUTES")
    assert not hasattr(planner_service, "_AUTO_MISSABLE_TYPES")


def test_no_auto_miss_sweep_job_is_registered():
    register_jobs()
    assert scheduler.get_job("auto_miss_sweep") is None


async def test_a_planned_past_block_is_never_flipped_by_time(db, sample_user):
    now = datetime(2026, 10, 19, 12, 0, tzinfo=UTC)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Forgotten focus",
        block_type="focus",
        source="manual",
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
        status="planned",
    )
    db.add(block)
    await db.flush()

    # Time passing writes nothing: no importable sweep, no scheduled job, and the
    # block keeps the status the user's plan gave it.
    assert not hasattr(planner_service, "sweep_auto_missed")
    register_jobs()
    assert scheduler.get_job("auto_miss_sweep") is None
    await db.refresh(block)
    assert block.status == "planned"
