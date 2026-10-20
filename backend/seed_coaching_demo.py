"""Seed a coaching demo day for browser verification (local dev DB only)."""

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

import app.main  # noqa: F401  (registers every model before any FK is resolved)
from app.core.db import async_session
from app.core.models import User
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.digest import build_digest
from app.domains.coaching.dispositions import list_day_items, set_disposition
from app.domains.daily_reflections.models import DailyReflection
from app.domains.planner.models import TimeBlock
from app.domains.suggestions.check_backs import stage_due_check_backs
from app.domains.tasks.models import Task

TZ = ZoneInfo("Asia/Kolkata")


async def main() -> None:
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.email == "aasish@test.com"))).scalar_one()
        user.timezone = "Asia/Kolkata"
        await db.commit()

        local_today = datetime.now(TZ).date()
        yesterday = local_today - timedelta(days=1)

        def utc_naive(day: date, hour: int, minute: int = 0) -> datetime:
            return (
                datetime.combine(day, time(hour, minute), tzinfo=TZ)
                .astimezone(UTC)
                .replace(tzinfo=None)
            )

        # Clean prior demo rows for this user/day so re-running is stable.
        await db.execute(
            delete(TimeBlock).where(
                TimeBlock.user_id == user.id,
                TimeBlock.title.in_(
                    [
                        "Deep work — coaching demo",
                        "Read — coaching demo",
                        "Yesterday: admin — coaching demo",
                    ]
                ),
            )
        )
        await db.execute(
            delete(Task).where(
                Task.user_id == user.id, Task.title == "Draft the coaching summary"
            )
        )
        await db.execute(
            delete(DailyReflection).where(
                DailyReflection.user_id == user.id, DailyReflection.date == local_today
            )
        )
        await db.commit()

        done = TimeBlock(
            user_id=user.id,
            title="Deep work — coaching demo",
            block_type="focus",
            life_area="work",
            source="manual",
            starts_at=utc_naive(local_today, 9),
            ends_at=utc_naive(local_today, 9, 45),
            status="planned",
        )
        open_block = TimeBlock(
            user_id=user.id,
            title="Read — coaching demo",
            block_type="focus",
            life_area="personal",
            source="manual",
            starts_at=utc_naive(local_today, 17),
            ends_at=utc_naive(local_today, 17, 45),
            status="planned",
        )
        missed_yesterday = TimeBlock(
            user_id=user.id,
            title="Yesterday: admin — coaching demo",
            block_type="task",
            life_area="work",
            source="manual",
            starts_at=utc_naive(yesterday, 15),
            ends_at=utc_naive(yesterday, 15, 30),
            status="missed",
        )
        task = Task(
            user_id=user.id,
            title="Draft the coaching summary",
            status="confirmed",
            priority=2,
            estimated_minutes=30,
            scheduled_date=local_today,
        )
        db.add_all([done, open_block, missed_yesterday, task])
        await db.flush()

        # One honest resolution today: the day line can say "1 done".
        await set_disposition(
            db,
            user.id,
            ref_type="time_block",
            ref_id=done.id,
            status="done",
            reason=None,
            day=local_today,
        )

        # A due promise becomes today's check-back.
        await commitments_service.create_commitment(
            db,
            user.id,
            what="Run twice this week",
            origin="conversation",
            due_at=local_today,
            check_back_at=local_today,
            today=local_today,
        )
        await db.commit()
        await stage_due_check_backs(db, user.id, today=local_today)
        await db.commit()

        # The digest is built from the real detectors (yesterday stays open).
        digest = await build_digest(db, user.id, today=local_today)
        await db.commit()

        db.add(
            DailyReflection(
                user_id=user.id,
                date=local_today,
                narrative=(
                    "You kept the morning block and left the afternoon one open. "
                    "One thing from yesterday is still waiting."
                ),
                reflection_question="What would make tomorrow's second block easier to start?",
                push_level_used=3,
                digest_items=[
                    {
                        "id": item.id,
                        "kind": item.kind,
                        "statement": item.statement,
                        "question": item.question,
                        "status": item.status,
                        "carried_from": item.carried_from.isoformat()
                        if item.carried_from
                        else None,
                        "answer_reason": item.answer_reason,
                    }
                    for item in digest
                ],
            )
        )
        await db.commit()

        items = await list_day_items(db, user.id, local_today)
        print(f"seeded user={user.email} tz={user.timezone} day={local_today}")
        print(f"day items: {[(i.title, i.status, bool(i.disposition)) for i in items]}")
        print(f"digest items: {[(i.kind, i.statement) for i in digest]}")


asyncio.run(main())
