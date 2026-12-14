from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.owner_scoped import OwnerScopedResource
from app.core.time import today as user_today
from app.core.time import user_tz
from app.domains.sleep import inference
from app.domains.sleep.models import (
    SleepActivityWindow,
    SleepDeviceWindow,
    SleepEvidenceSession,
    SleepLog,
)

sleep_logs = OwnerScopedResource(SleepLog, label="Sleep log", effect=EffectResource.sleep)


async def list_recent_sleep_logs(db: AsyncSession, user_id: str, days: int) -> list[SleepLog]:
    return await sleep_logs.recent(db, user_id, days, today=await user_today(db, user_id))


async def get_sleep_log(db: AsyncSession, user_id: str, log_id: str) -> SleepLog | None:
    return await sleep_logs.get(db, user_id, log_id)


async def create_sleep_log(db: AsyncSession, user_id: str, data: dict) -> SleepLog:
    return await sleep_logs.create(db, user_id, data)


async def delete_sleep_log(db: AsyncSession, sleep_log: SleepLog) -> None:
    await sleep_logs.delete(db, sleep_log)


# --- Device sleep evidence + inference (#194) --------------------------------


def _naive_utc(value: datetime) -> datetime:
    """Normalize an incoming instant to the naive-UTC shape the schema stores."""
    return value.astimezone(UTC).replace(tzinfo=None)


def _aware_utc(value: datetime) -> datetime:
    """Turn a stored naive-UTC instant back into an aware UTC instant."""
    return value.replace(tzinfo=UTC)


async def record_sleep_evidence(
    db: AsyncSession,
    user_id: str,
    *,
    sessions: Sequence[Any] | None = None,
    activity_windows: Sequence[Any] | None = None,
    device_windows: Sequence[Any] | None = None,
) -> None:
    """Replace the device's retained sleep-evidence snapshot and prune stale rows.

    ``None`` means "this client sent no evidence for that category", so the
    stored rows are left untouched (older apps keep syncing); a present list —
    including an empty one — replaces that category because #175 uploads its
    full retained snapshot each sync. Rows are the validated
    ``health_connect.schemas`` import models; they are duck-typed so the domain
    edge stays ``health_connect -> sleep`` (the reverse would close a cycle).
    """
    if sessions is not None:
        await db.execute(
            delete(SleepEvidenceSession).where(SleepEvidenceSession.user_id == user_id)
        )
        db.add_all(
            [
                SleepEvidenceSession(
                    user_id=user_id,
                    source_id=row.source_id,
                    started_at=_naive_utc(row.start_time),
                    ended_at=_naive_utc(row.end_time),
                    source_label=row.source_label,
                    stage_minutes=row.stage_minutes or None,
                )
                for row in sessions
            ]
        )
    if activity_windows is not None:
        await db.execute(delete(SleepActivityWindow).where(SleepActivityWindow.user_id == user_id))
        db.add_all(
            [
                SleepActivityWindow(
                    user_id=user_id,
                    started_at=_naive_utc(row.start_time),
                    ended_at=_naive_utc(row.end_time),
                    kind=row.kind,
                )
                for row in activity_windows
            ]
        )
    if device_windows is not None:
        await db.execute(delete(SleepDeviceWindow).where(SleepDeviceWindow.user_id == user_id))
        db.add_all(
            [
                SleepDeviceWindow(
                    user_id=user_id,
                    started_at=_naive_utc(row.start_time),
                    ended_at=_naive_utc(row.end_time),
                    source=row.source,
                    confidence=row.confidence,
                    evidence=_window_evidence(row.evidence),
                )
                for row in device_windows
            ]
        )

    await _prune_sleep_evidence(db, user_id)
    await db.flush()
    write_effect(EffectResource.sleep)


def _window_evidence(evidence: Any) -> dict:
    """Store only the evidence counts the window carries."""
    stored = {
        "sleep_sessions": evidence.sleep_sessions,
        "activity_gap_minutes": evidence.activity_gap_minutes,
    }
    if evidence.stage_minutes:
        stored["stage_minutes"] = evidence.stage_minutes
    return stored


async def _prune_sleep_evidence(db: AsyncSession, user_id: str) -> None:
    """Enforce the server's 14-day sleep-evidence retention."""
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=inference.RETENTION_DAYS)
    await db.execute(
        delete(SleepEvidenceSession).where(
            SleepEvidenceSession.user_id == user_id,
            SleepEvidenceSession.ended_at < cutoff,
        )
    )
    await db.execute(
        delete(SleepActivityWindow).where(
            SleepActivityWindow.user_id == user_id,
            SleepActivityWindow.ended_at < cutoff,
        )
    )
    await db.execute(
        delete(SleepDeviceWindow).where(
            SleepDeviceWindow.user_id == user_id,
            SleepDeviceWindow.ended_at < cutoff,
        )
    )


async def read_sleep_inference(
    db: AsyncSession,
    user_id: str,
    *,
    days: int = inference.DEFAULT_DAYS,
    until: date | None = None,
) -> inference.SleepInference:
    """The coach-facing sleep picture: inferred windows for the last ``days`` nights.

    Cache-free and deterministic: reads the retained evidence plus the user's
    own ``SleepLog`` nights (the manual fallback that overrides inference), then
    runs the pure rules in :mod:`app.domains.sleep.inference`. No device call,
    no Google call, no writes — safe to call on every coach turn.
    """
    now = datetime.now(UTC)
    tz = await user_tz(db, user_id)
    if until is not None:
        # The ``days`` nights ending on ``until`` (night ``until`` included), so a
        # past week costs the same as this one (#581's Day card).
        now = min(now, datetime.combine(until + timedelta(days=1), time(0), tzinfo=tz))
    nights = inference.completed_nights(now, tz, days)
    if not nights:
        return inference.SleepInference(
            nights=(),
            usual_window=None,
            nights_with_evidence=0,
            nights_total=0,
            timezone=str(tz),
        )

    first_night_start = _naive_utc(nights[0].starts_at)
    session_rows = (
        (
            await db.execute(
                select(SleepEvidenceSession)
                .where(
                    SleepEvidenceSession.user_id == user_id,
                    SleepEvidenceSession.ended_at >= first_night_start,
                )
                .order_by(SleepEvidenceSession.started_at)
            )
        )
        .scalars()
        .all()
    )
    activity_rows = (
        (
            await db.execute(
                select(SleepActivityWindow)
                .where(
                    SleepActivityWindow.user_id == user_id,
                    SleepActivityWindow.ended_at >= first_night_start,
                )
                .order_by(SleepActivityWindow.started_at)
            )
        )
        .scalars()
        .all()
    )
    device_rows = (
        (
            await db.execute(
                select(SleepDeviceWindow)
                .where(
                    SleepDeviceWindow.user_id == user_id,
                    SleepDeviceWindow.ended_at >= first_night_start,
                )
                .order_by(SleepDeviceWindow.started_at)
            )
        )
        .scalars()
        .all()
    )

    # Newest log wins when a date has more than one, matching the "correct once,
    # it overrides" contract; a log with only one bound is not usable.
    log_rows = (
        (
            await db.execute(
                select(SleepLog)
                .where(
                    SleepLog.user_id == user_id,
                    SleepLog.date >= nights[0].local_date,
                    SleepLog.date <= nights[-1].local_date,
                )
                .order_by(SleepLog.updated_at.desc())
            )
        )
        .scalars()
        .all()
    )
    manual: list[inference.ManualSleep] = []
    seen_dates: set = set()
    for log in log_rows:
        if log.date in seen_dates or log.bed_time is None or log.wake_time is None:
            continue
        seen_dates.add(log.date)
        manual.append(
            inference.ManualSleep(
                local_date=log.date,
                bed_time=log.bed_time,
                wake_time=log.wake_time,
            )
        )

    return inference.infer_sleep(
        now,
        tz,
        sessions=[
            inference.EvidenceSession(
                source_id=row.source_id,
                start=_aware_utc(row.started_at),
                end=_aware_utc(row.ended_at),
                source_label=row.source_label,
                stage_minutes=row.stage_minutes or {},
            )
            for row in session_rows
        ],
        activity_windows=[
            inference.ActivityWindow(
                start=_aware_utc(row.started_at),
                end=_aware_utc(row.ended_at),
                kind=row.kind,
            )
            for row in activity_rows
        ],
        device_windows=_device_window_values(device_rows),
        manual=manual,
        days=days,
    )


def _device_window_values(rows: Sequence[SleepDeviceWindow]) -> list[inference.DeviceWindow]:
    """Map stored device windows, skipping rows whose enum values drifted."""
    windows: list[inference.DeviceWindow] = []
    for row in rows:
        try:
            source = inference.SleepSource(row.source)
            confidence = inference.SleepConfidence(row.confidence)
        except ValueError:
            continue
        evidence = row.evidence or {}
        windows.append(
            inference.DeviceWindow(
                start=_aware_utc(row.started_at),
                end=_aware_utc(row.ended_at),
                source=source,
                confidence=confidence,
                sleep_sessions=int(evidence.get("sleep_sessions") or 0),
                activity_gap_minutes=int(evidence.get("activity_gap_minutes") or 0),
                stage_minutes=evidence.get("stage_minutes") or None,
            )
        )
    return windows
