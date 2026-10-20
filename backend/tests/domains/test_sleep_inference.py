"""Tests for the pure sleep/wake inference rules (#194) — no DB, no network."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domains.sleep import inference as inf

IST = ZoneInfo("Asia/Kolkata")
# 11:30 IST on 2026-10-20: the night ending 2026-10-20 is still in progress, so
# the newest completed night is the one ending 2026-10-19.
NOW = datetime(2026, 10, 20, 6, 0, tzinfo=UTC)
NIGHT = date(2026, 10, 19)


def at(day: date, hour: int, minute: int = 0, tz: ZoneInfo = IST) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)


def session(
    source_id: str,
    start: datetime,
    end: datetime,
    stages: dict[str, int] | None = None,
) -> inf.EvidenceSession:
    return inf.EvidenceSession(
        source_id=source_id, start=start, end=end, stage_minutes=stages or {}
    )


def activity_span(
    start: datetime,
    end: datetime,
    kind: str = "inactive",
) -> inf.ActivityWindow:
    return inf.ActivityWindow(start=start, end=end, kind=kind)


def device_window(
    start: datetime,
    end: datetime,
    source: inf.SleepSource,
    confidence: inf.SleepConfidence,
    sessions: int = 0,
    gap: int = 0,
    stages: dict[str, int] | None = None,
) -> inf.DeviceWindow:
    return inf.DeviceWindow(
        start=start,
        end=end,
        source=source,
        confidence=confidence,
        sleep_sessions=sessions,
        activity_gap_minutes=gap,
        stage_minutes=stages,
    )


def resolved_for(result: inf.SleepInference, day: date = NIGHT) -> inf.SleepWindow | None:
    return next(night.resolved for night in result.nights if night.local_date == day)


# --- nights ------------------------------------------------------------------


def test_completed_nights_are_the_last_14_oldest_first_and_skip_partial():
    nights = inf.completed_nights(NOW, IST, 14)

    assert len(nights) == 14
    assert nights[-1].local_date == NIGHT
    assert nights[0].local_date == date(2026, 10, 6)
    # 20:00 → 12:00 local, never a partial night.
    assert nights[-1].starts_at == at(NIGHT - timedelta(days=1), 20)
    assert nights[-1].ends_at == at(NIGHT, 12)
    assert all(night.ends_at <= NOW.astimezone(IST) for night in nights)


def test_completed_nights_use_the_profile_timezone():
    instant = datetime(2026, 10, 20, 7, 0, tzinfo=UTC)  # 12:30 IST

    utc_nights = inf.completed_nights(instant, ZoneInfo("UTC"), 2)
    ist_nights = inf.completed_nights(instant, IST, 2)

    assert utc_nights[-1].local_date == date(2026, 10, 19)
    assert ist_nights[-1].local_date == date(2026, 10, 20)


def test_nap_outside_the_night_bucket_is_not_a_sleep_window():
    nap = session("nap", at(NIGHT, 13), at(NIGHT, 15))

    result = inf.infer_sleep(NOW, IST, sessions=[nap])

    assert result.nights_with_evidence == 0
    assert all(night.resolved is None for night in result.nights)


# --- Health Connect derivation ----------------------------------------------


def test_health_connect_window_merges_sessions_across_a_short_gap():
    sessions = [
        session(
            "a",
            at(NIGHT - timedelta(days=1), 22, 30),
            at(NIGHT, 2),
            stages={"deep": 95, "light": 120},
        ),
        session("b", at(NIGHT, 2, 30), at(NIGHT, 7), stages={"light": 210, "rem": 80}),
    ]

    result = inf.infer_sleep(NOW, IST, sessions=sessions)
    window = resolved_for(result)

    assert window is not None
    assert window.source is inf.SleepSource.health_connect
    assert window.starts_at == at(NIGHT - timedelta(days=1), 22, 30)
    assert window.ends_at == at(NIGHT, 7)
    assert window.evidence.sleep_sessions == 2
    assert window.evidence.stage_minutes == {"deep": 95, "light": 330, "rem": 80}
    assert window.confidence is inf.SleepConfidence.high
    assert window.signal_eligible is True


def test_health_connect_sessions_beyond_the_merge_gap_stay_separate():
    short = session("short", at(NIGHT - timedelta(days=1), 22), at(NIGHT, 0))
    long = session("long", at(NIGHT, 2), at(NIGHT, 7), stages={"light": 300})

    result = inf.infer_sleep(NOW, IST, sessions=[short, long])
    window = resolved_for(result)

    assert window is not None
    # The longest cluster wins; the 2-hour gap is not bridged.
    assert window.starts_at == at(NIGHT, 2)
    assert window.ends_at == at(NIGHT, 7)
    assert window.evidence.sleep_sessions == 1


def test_health_connect_confidence_boundaries():
    cases = [
        (timedelta(hours=4, minutes=30), {"deep": 100}, inf.SleepConfidence.high),
        (timedelta(hours=4, minutes=30), None, inf.SleepConfidence.medium),
        (timedelta(hours=5), None, inf.SleepConfidence.medium),
        (timedelta(hours=2), None, inf.SleepConfidence.low),
        (timedelta(hours=2), {"light": 60}, inf.SleepConfidence.medium),
    ]
    for duration, stages, expected in cases:
        start = at(NIGHT - timedelta(days=1), 23)
        result = inf.infer_sleep(
            NOW,
            IST,
            sessions=[session("s", start, start + duration, stages=stages)],
        )
        window = resolved_for(result)
        assert window is not None, (duration, stages)
        assert window.confidence is expected, (duration, stages)


def test_low_confidence_health_connect_is_not_signal_eligible():
    start = at(NIGHT - timedelta(days=1), 23)
    result = inf.infer_sleep(NOW, IST, sessions=[session("s", start, start + timedelta(hours=2))])

    window = resolved_for(result)
    assert window is not None
    assert window.confidence is inf.SleepConfidence.low
    assert window.signal_eligible is False
    assert window.suppression_reason == "low_confidence"


# --- priority ----------------------------------------------------------------


def test_health_connect_beats_phone_activity():
    hc = session(
        "hc",
        at(NIGHT - timedelta(days=1), 22, 30),
        at(NIGHT, 6, 45),
        stages={"deep": 95, "light": 210, "rem": 80},
    )
    inactive = activity_span(at(NIGHT - timedelta(days=1), 21), at(NIGHT, 8))

    result = inf.infer_sleep(NOW, IST, sessions=[hc], activity_windows=[inactive])
    window = resolved_for(result)

    assert window is not None
    assert window.source is inf.SleepSource.health_connect
    assert window.evidence.sleep_sessions == 1
    assert window.evidence.activity_gap_minutes == 0


def test_watch_device_window_outranks_phone_activity():
    watch = device_window(
        at(NIGHT - timedelta(days=1), 23),
        at(NIGHT, 6),
        inf.SleepSource.watch,
        inf.SleepConfidence.medium,
    )
    phone = device_window(
        at(NIGHT - timedelta(days=1), 22),
        at(NIGHT, 7),
        inf.SleepSource.phone_activity,
        inf.SleepConfidence.medium,
        gap=540,
    )

    result = inf.infer_sleep(NOW, IST, device_windows=[watch, phone])
    window = resolved_for(result)

    assert window is not None
    assert window.source is inf.SleepSource.watch
    assert window.signal_eligible is True


def test_health_connect_device_window_fallback_when_summaries_are_gone():
    health_connect = device_window(
        at(NIGHT - timedelta(days=1), 22, 15),
        at(NIGHT, 6, 30),
        inf.SleepSource.health_connect,
        inf.SleepConfidence.medium,
        sessions=2,
        stages={"light": 300},
    )

    result = inf.infer_sleep(NOW, IST, device_windows=[health_connect])
    window = resolved_for(result)

    assert window is not None
    assert window.source is inf.SleepSource.health_connect
    assert window.confidence is inf.SleepConfidence.medium
    assert window.evidence.sleep_sessions == 2
    assert window.evidence.stage_minutes == {"light": 300}


# --- phone activity ----------------------------------------------------------


def test_phone_activity_fallback_uses_the_longest_inactive_span():
    activity = [
        activity_span(at(NIGHT - timedelta(days=1), 21), at(NIGHT, 1)),  # 4 h
        activity_span(at(NIGHT, 2), at(NIGHT, 8, 30)),  # 6.5 h, clipped at 12:00
    ]

    result = inf.infer_sleep(NOW, IST, activity_windows=activity)
    window = resolved_for(result)

    assert window is not None
    assert window.source is inf.SleepSource.phone_activity
    assert window.starts_at == at(NIGHT, 2)
    assert window.ends_at == at(NIGHT, 8, 30)
    assert window.confidence is inf.SleepConfidence.medium
    assert window.signal_eligible is False
    assert window.suppression_reason == "phone_activity_only"


def test_phone_activity_interruption_downgrades_to_low():
    activity = [
        activity_span(at(NIGHT - timedelta(days=1), 22), at(NIGHT, 6, 30)),
        activity_span(at(NIGHT, 1), at(NIGHT, 1, 30), kind="active"),  # 30 min awake > 15 min
    ]

    result = inf.infer_sleep(NOW, IST, activity_windows=activity)
    window = resolved_for(result)

    assert window is not None
    assert window.confidence is inf.SleepConfidence.low
    assert window.signal_eligible is False
    assert window.suppression_reason == "phone_activity_only"


def test_phone_activity_under_four_hours_is_not_a_window():
    activity = [activity_span(at(NIGHT, 2), at(NIGHT, 5))]

    result = inf.infer_sleep(NOW, IST, activity_windows=activity)

    assert result.nights_with_evidence == 0
    assert resolved_for(result) is None


# --- manual override ---------------------------------------------------------


def test_manual_override_wins_and_keeps_the_inferred_window():
    hc = session(
        "hc",
        at(NIGHT - timedelta(days=1), 22, 30),
        at(NIGHT, 6, 45),
        stages={"deep": 95},
    )
    manual = inf.ManualSleep(local_date=NIGHT, bed_time=time(23, 0), wake_time=time(7, 30))

    result = inf.infer_sleep(NOW, IST, sessions=[hc], manual=[manual])
    night = next(n for n in result.nights if n.local_date == NIGHT)

    assert night.is_manual_override is True
    assert night.resolved is not None and night.resolved.source is inf.SleepSource.manual
    assert night.resolved.starts_at == at(NIGHT - timedelta(days=1), 23)
    assert night.resolved.ends_at == at(NIGHT, 7, 30)
    assert night.resolved.signal_eligible is True
    assert night.inferred is not None and night.inferred.source is inf.SleepSource.health_connect


def test_manual_sleep_window_handles_after_midnight_bedtime():
    entry = inf.ManualSleep(local_date=NIGHT, bed_time=time(1, 0), wake_time=time(8, 30))

    window_ = inf.manual_sleep_window(entry, IST)

    assert window_ is not None
    assert window_.starts_at == at(NIGHT, 1)
    assert window_.ends_at == at(NIGHT, 8, 30)
    assert window_.source is inf.SleepSource.manual


def test_manual_sleep_window_rejects_missing_or_degenerate_nights():
    assert inf.manual_sleep_window(None, IST) is None
    same_time = inf.ManualSleep(local_date=NIGHT, bed_time=time(7), wake_time=time(7))
    assert inf.manual_sleep_window(same_time, IST) is None


# --- usual sleep window ------------------------------------------------------


def _manual_nights(*times: tuple[time, time]) -> list[inf.ManualSleep]:
    return [
        inf.ManualSleep(
            local_date=NIGHT - timedelta(days=len(times) - 1 - index),
            bed_time=bed,
            wake_time=wake,
        )
        for index, (bed, wake) in enumerate(times)
    ]


def test_usual_window_uses_a_circular_median_bed_time():
    manual = _manual_nights(
        (time(22, 0), time(6, 0)),
        (time(22, 30), time(6, 15)),
        (time(23, 30), time(6, 30)),
        (time(0, 30), time(7, 0)),
        (time(1, 0), time(7, 15)),
    )

    result = inf.infer_sleep(NOW, IST, manual=manual)

    assert result.usual_window is not None
    assert result.usual_window.bed_time == time(23, 30)
    assert result.usual_window.nights_used == 5
    assert result.usual_window.confidence is inf.SleepConfidence.medium
    assert result.usual_window.source_mix == {"manual": 5}


def test_usual_window_confidence_thresholds():
    cases = [
        (7, inf.SleepConfidence.high),
        (4, inf.SleepConfidence.medium),
        (3, inf.SleepConfidence.low),
    ]
    for count, expected in cases:
        manual = _manual_nights(*[(time(22, 30), time(6, 45))] * count)
        result = inf.infer_sleep(NOW, IST, manual=manual)
        assert result.usual_window is not None
        assert result.usual_window.nights_used == count
        assert result.usual_window.confidence is expected


def test_usual_window_is_none_without_signal_eligible_nights():
    activity = [activity_span(at(NIGHT - timedelta(days=1), 22), at(NIGHT, 7))]

    result = inf.infer_sleep(NOW, IST, activity_windows=activity)

    assert result.usual_window is None


def test_no_evidence_means_no_claim():
    result = inf.infer_sleep(NOW, IST)

    assert result.nights_total == 14
    assert result.nights_with_evidence == 0
    assert all(night.resolved is None for night in result.nights)
    assert result.usual_window is None
    assert result.timezone == "Asia/Kolkata"
