"""Sleep evidence receiver + inference read seam (#194).

The device-authenticated `/api/health-connect/sync` route gains three additive
fields from #175; these tests cover persistence, backward compatibility,
validation, retention, and the coach-facing `read_sleep_inference` seam. No
network: device auth is a real wellbeing token, the evidence is seeded payload.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import bcrypt
import pytest
from sqlalchemy import func, select

from app.domains.health_connect.models import HealthConnectSync
from app.domains.sleep import inference as inf
from app.domains.sleep import service
from app.domains.sleep.models import (
    SleepActivityWindow,
    SleepDeviceWindow,
    SleepEvidenceSession,
    SleepLog,
)
from app.domains.wellbeing.models import WellbeingDevice

IST = ZoneInfo("Asia/Kolkata")
DEVICE_CREDENTIAL = "device-test-value"


# --- fixtures / helpers ------------------------------------------------------


def _local_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _night(offset: int = 2) -> date:
    """A night that is certainly complete, robust against the wall clock."""
    return _local_today() - timedelta(days=offset)


def _instant(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)


def _sleep_session(source_id: str = "sleep-1", night: date | None = None) -> dict:
    night = night or _night()
    return {
        "source_id": source_id,
        "start_time": _instant(night - timedelta(days=1), 22, 30).isoformat(),
        "end_time": _instant(night, 6, 45).isoformat(),
        "source_label": "com.google.android.apps.healthdata",
        "stage_minutes": {"deep": 95, "light": 210, "rem": 80, "awake": 18, "new_stage": 5},
    }


def _activity_window(night: date | None = None, kind: str = "inactive") -> dict:
    night = night or _night()
    return {
        "start_time": _instant(night - timedelta(days=1), 22, 10).isoformat(),
        "end_time": _instant(night, 6, 40).isoformat(),
        "kind": kind,
        "source": "phone_activity",
    }


def _device_window(night: date | None = None) -> dict:
    night = night or _night()
    return {
        "start_time": _instant(night - timedelta(days=1), 22, 30).isoformat(),
        "end_time": _instant(night, 6, 45).isoformat(),
        "source": "health_connect",
        "confidence": "high",
        "evidence": {
            "sleep_sessions": 1,
            "activity_gap_minutes": 495,
            "stage_minutes": {"deep": 95, "light": 210, "rem": 80, "awake": 18},
        },
    }


async def _device(db, user) -> WellbeingDevice:
    device = WellbeingDevice(
        user_id=user.id,
        name="Pixel",
        token_hash=bcrypt.hashpw(DEVICE_CREDENTIAL.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    return device


def _headers(device: WellbeingDevice) -> dict[str, str]:
    return {"Authorization": f"Bearer {device.id}.{DEVICE_CREDENTIAL}"}


async def _post_sync(client, device: WellbeingDevice, **payload):
    return await client.post(
        "/api/health-connect/sync",
        headers=_headers(device),
        json={"cursor": "v1", **payload},
    )


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


# --- receiver ----------------------------------------------------------------


async def test_device_sync_persists_sleep_evidence_and_declares_effects(client, db, sample_user):
    device = await _device(db, sample_user)
    night = _night()

    response = await _post_sync(
        client,
        device,
        sleep_sessions=[_sleep_session()],
        activity_windows=[_activity_window()],
        sleep_windows=[_device_window()],
    )

    assert response.status_code == 200, response.text
    effects = response.headers.get("x-data-effects", "").split(",")
    assert "health" in effects
    assert "sleep" in effects

    session = await db.scalar(select(SleepEvidenceSession))
    assert session is not None
    assert session.source_id == "sleep-1"
    # Stored naive UTC; the payload carried the device's local offset.
    assert session.started_at == _naive_utc(_instant(night - timedelta(days=1), 22, 30))
    assert session.ended_at == _naive_utc(_instant(night, 6, 45))
    assert session.source_label == "com.google.android.apps.healthdata"
    # Canonical stages only; the unknown stage is dropped, zeroes are omitted.
    assert session.stage_minutes == {"awake": 18, "deep": 95, "light": 210, "rem": 80}

    activity = await db.scalar(select(SleepActivityWindow))
    assert activity is not None
    assert activity.kind == "inactive"

    device_window = await db.scalar(select(SleepDeviceWindow))
    assert device_window is not None
    assert (device_window.source, device_window.confidence) == ("health_connect", "high")
    assert device_window.evidence["sleep_sessions"] == 1
    assert device_window.evidence["stage_minutes"]["deep"] == 95


async def test_sync_without_sleep_fields_leaves_existing_evidence_untouched(
    client, db, sample_user
):
    """An older app that omits the additive fields must change nothing."""
    device = await _device(db, sample_user)
    first = await _post_sync(
        client, device, sleep_sessions=[_sleep_session()], sleep_windows=[_device_window()]
    )
    assert first.status_code == 200

    response = await client.post(
        "/api/health-connect/sync", headers=_headers(device), json={"cursor": "v2"}
    )

    assert response.status_code == 200
    assert "sleep" not in response.headers.get("x-data-effects", "").split(",")
    assert await _count(db, SleepEvidenceSession) == 1
    assert await _count(db, SleepDeviceWindow) == 1


async def test_present_empty_category_replaces_only_that_category(client, db, sample_user):
    device = await _device(db, sample_user)
    await _post_sync(
        client,
        device,
        sleep_sessions=[_sleep_session()],
        activity_windows=[_activity_window()],
        sleep_windows=[_device_window()],
    )

    response = await _post_sync(client, device, sleep_sessions=[])

    assert response.status_code == 200
    assert await _count(db, SleepEvidenceSession) == 0
    assert await _count(db, SleepActivityWindow) == 1
    assert await _count(db, SleepDeviceWindow) == 1


async def test_sync_replaces_the_retained_snapshot(client, db, sample_user):
    device = await _device(db, sample_user)
    await _post_sync(client, device, sleep_sessions=[_sleep_session("old")])

    response = await _post_sync(client, device, sleep_sessions=[_sleep_session("new", _night(3))])

    assert response.status_code == 200
    ids = [
        row.source_id for row in (await db.execute(select(SleepEvidenceSession))).scalars().all()
    ]
    assert ids == ["new"]


async def test_sync_status_categories_are_unchanged(client, db):
    """The additive payload must not move the existing /status contract."""
    registration = await client.post(
        "/api/auth/register",
        json={"email": "sleep-status@e.com", "password": "p", "name": "Status"},
    )
    user_id = registration.json()["user"]["id"]
    device = WellbeingDevice(
        user_id=user_id,
        name="Pixel",
        token_hash=bcrypt.hashpw(DEVICE_CREDENTIAL.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    await _post_sync(client, device, sleep_sessions=[_sleep_session()])

    response = await client.get(
        "/api/health-connect/status",
        headers={"Authorization": f"Bearer {registration.json()['token']}"},
    )

    assert response.status_code == 200
    assert response.json()["categories"] == ["periods", "steps", "workouts"]


async def test_disconnected_user_cannot_sync_sleep_evidence(client, db, sample_user):
    device = await _device(db, sample_user)
    db.add(
        HealthConnectSync(
            user_id=sample_user.id,
            connected_at=_naive_utc(datetime.now(UTC)),
            disconnected_at=_naive_utc(datetime.now(UTC)),
        )
    )
    await db.flush()

    response = await _post_sync(client, device, sleep_sessions=[_sleep_session()])

    assert response.status_code == 409
    assert await _count(db, SleepEvidenceSession) == 0


BEHAVIOUR_OVERRIDES = {
    "naive instant": {
        "sleep_sessions": [{**_sleep_session(), "start_time": "2026-10-18T22:30:00"}]
    },
    "end before start": {
        "sleep_sessions": [
            {
                **_sleep_session(),
                "end_time": _instant(_night(), 6, 45).isoformat(),
                "start_time": _instant(_night(), 7).isoformat(),
            }
        ]
    },
    "session over 24h": {
        "sleep_sessions": [
            {
                **_sleep_session(),
                "start_time": _instant(_night() - timedelta(days=2), 6).isoformat(),
                "end_time": _instant(_night() + timedelta(days=1), 7).isoformat(),
            }
        ]
    },
    "bad confidence": {"sleep_windows": [{**_device_window(), "confidence": "certain"}]},
    "bad source": {"sleep_windows": [{**_device_window(), "source": "oracle"}]},
    "bad activity kind": {"activity_windows": [{**_activity_window(), "kind": "sleeping"}]},
    "stage minutes too large": {
        "sleep_sessions": [{**_sleep_session(), "stage_minutes": {"deep": 2000}}]
    },
    "duplicate session source_id": {
        "sleep_sessions": [_sleep_session("dup"), _sleep_session("dup", _night(3))]
    },
    "duplicate window identity": {"sleep_windows": [_device_window(), _device_window()]},
    "too many sessions": {
        "sleep_sessions": [
            _sleep_session(f"s-{index}", _night(index % 13 + 2)) for index in range(49)
        ]
    },
}


@pytest.mark.parametrize("label,payload", BEHAVIOUR_OVERRIDES.items(), ids=BEHAVIOUR_OVERRIDES)
async def test_invalid_sleep_payload_is_rejected_without_partial_writes(
    client, db, sample_user, label, payload
):
    device = await _device(db, sample_user)

    response = await _post_sync(client, device, **payload)

    assert response.status_code == 422, (label, response.text)
    assert await _count(db, SleepEvidenceSession) == 0
    assert await _count(db, SleepActivityWindow) == 0
    assert await _count(db, SleepDeviceWindow) == 0


async def test_retention_prunes_evidence_older_than_14_days(client, db, sample_user):
    device = await _device(db, sample_user)
    old_night = _local_today() - timedelta(days=20)
    recent_night = _night(2)
    db.add_all(
        [
            SleepEvidenceSession(
                user_id=sample_user.id,
                source_id="old",
                started_at=_naive_utc(_instant(old_night - timedelta(days=1), 22)),
                ended_at=_naive_utc(_instant(old_night, 6)),
            ),
            SleepEvidenceSession(
                user_id=sample_user.id,
                source_id="recent",
                started_at=_naive_utc(_instant(recent_night - timedelta(days=1), 22)),
                ended_at=_naive_utc(_instant(recent_night, 6)),
            ),
        ]
    )
    await db.flush()

    response = await _post_sync(client, device, sleep_windows=[])

    assert response.status_code == 200
    ids = {row.source_id for row in (await db.execute(select(SleepEvidenceSession))).scalars()}
    assert ids == {"recent"}


# --- read seam ---------------------------------------------------------------


async def test_read_seam_infers_the_last_14_nights_with_confidence(db, sample_user):
    for offset in (2, 3, 4):
        night = _night(offset)
        db.add(
            SleepEvidenceSession(
                user_id=sample_user.id,
                source_id=f"hc-{offset}",
                started_at=_naive_utc(_instant(night - timedelta(days=1), 22, 30)),
                ended_at=_naive_utc(_instant(night, 6, 45)),
                stage_minutes={"deep": 95, "light": 210, "rem": 80},
            )
        )
    await db.flush()

    result = await service.read_sleep_inference(db, sample_user.id)

    assert result.nights_total == inf.DEFAULT_DAYS
    assert result.nights_with_evidence == 3
    assert result.timezone == "Asia/Kolkata"
    for offset in (2, 3, 4):
        night = next(n for n in result.nights if n.local_date == _night(offset))
        assert night.resolved is not None
        assert night.resolved.source is inf.SleepSource.health_connect
        assert night.resolved.confidence is inf.SleepConfidence.high
        assert night.resolved.signal_eligible is True
        # Read boundary is the user's local clock (Ruling 12).
        assert night.resolved.starts_at.utcoffset() == timedelta(hours=5, minutes=30)
        assert (night.resolved.starts_at.hour, night.resolved.starts_at.minute) == (22, 30)
    assert result.usual_window is not None
    assert result.usual_window.nights_used == 3
    assert result.usual_window.bed_time == time(22, 30)
    assert result.usual_window.wake_time == time(6, 45)
    assert result.usual_window.source_mix == {"health_connect": 3}


async def test_manual_sleep_log_overrides_the_inferred_window(db, sample_user):
    night = _night(2)
    db.add(
        SleepEvidenceSession(
            user_id=sample_user.id,
            source_id="hc",
            started_at=_naive_utc(_instant(night - timedelta(days=1), 22, 30)),
            ended_at=_naive_utc(_instant(night, 6, 45)),
            stage_minutes={"deep": 95},
        )
    )
    db.add(
        SleepLog(
            user_id=sample_user.id,
            date=night,
            bed_time=time(23, 0),
            wake_time=time(7, 30),
            status="confirmed",
        )
    )
    await db.flush()

    result = await service.read_sleep_inference(db, sample_user.id)

    resolved = next(n for n in result.nights if n.local_date == night)
    assert resolved.is_manual_override is True
    assert resolved.resolved is not None and resolved.resolved.source is inf.SleepSource.manual
    assert (resolved.resolved.starts_at.hour, resolved.resolved.starts_at.minute) == (23, 0)
    assert (resolved.resolved.ends_at.hour, resolved.resolved.ends_at.minute) == (7, 30)
    # The evidence-derived window is kept for transparency.
    assert resolved.inferred is not None
    assert resolved.inferred.source is inf.SleepSource.health_connect
    assert result.usual_window is not None
    assert result.usual_window.source_mix == {"manual": 1}


async def test_manual_log_with_a_single_bound_does_not_override(db, sample_user):
    night = _night(2)
    db.add(SleepLog(user_id=sample_user.id, date=night, bed_time=time(23, 0)))
    await db.flush()

    result = await service.read_sleep_inference(db, sample_user.id)

    assert next(n for n in result.nights if n.local_date == night).resolved is None


async def test_read_seam_phone_only_evidence_is_not_signal_eligible(db, sample_user):
    night = _night(2)
    db.add(
        SleepActivityWindow(
            user_id=sample_user.id,
            started_at=_naive_utc(_instant(night - timedelta(days=1), 21)),
            ended_at=_naive_utc(_instant(night, 7)),
            kind="inactive",
        )
    )
    await db.flush()

    result = await service.read_sleep_inference(db, sample_user.id)

    resolved = next(n for n in result.nights if n.local_date == night)
    assert resolved.resolved is not None
    assert resolved.resolved.source is inf.SleepSource.phone_activity
    assert resolved.resolved.signal_eligible is False
    assert resolved.resolved.suppression_reason == "phone_activity_only"
    assert result.usual_window is None


async def test_read_seam_with_no_evidence_makes_no_claim(db, sample_user):
    result = await service.read_sleep_inference(db, sample_user.id)

    assert result.nights_total == inf.DEFAULT_DAYS
    assert result.nights_with_evidence == 0
    assert all(night.resolved is None for night in result.nights)
    assert result.usual_window is None


async def test_read_seam_is_read_only(db, sample_user):
    night = _night(2)
    db.add(
        SleepEvidenceSession(
            user_id=sample_user.id,
            source_id="hc",
            started_at=_naive_utc(_instant(night - timedelta(days=1), 22, 30)),
            ended_at=_naive_utc(_instant(night, 6, 45)),
        )
    )
    await db.flush()
    before = (
        await _count(db, SleepEvidenceSession),
        await _count(db, SleepActivityWindow),
        await _count(db, SleepDeviceWindow),
    )

    await service.read_sleep_inference(db, sample_user.id)
    await service.read_sleep_inference(db, sample_user.id)

    after = (
        await _count(db, SleepEvidenceSession),
        await _count(db, SleepActivityWindow),
        await _count(db, SleepDeviceWindow),
    )
    assert before == after


async def test_read_seam_is_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other-sleep@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    night = _night(2)
    db.add(
        SleepEvidenceSession(
            user_id=sample_user.id,
            source_id="hc",
            started_at=_naive_utc(_instant(night - timedelta(days=1), 22, 30)),
            ended_at=_naive_utc(_instant(night, 6, 45)),
        )
    )
    await db.flush()

    other_result = await service.read_sleep_inference(db, other.id)

    assert other_result.nights_with_evidence == 0
