"""Coach consent semantics and enforcement (#171)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.core.models import InputSource
from app.domains.settings.consent import (
    CONSENT_FAMILIES,
    DEFAULT_COACH_SOURCES,
    ConsentFamily,
    allows_read,
    enabled_families,
    normalize_coach_sources,
)
from app.domains.settings.service import (
    get_coach_sources,
    get_or_create,
    may_read,
    update_settings,
)
from app.domains.sleep.models import SleepLog


def test_defaults_are_conservative():
    assert DEFAULT_COACH_SOURCES == {
        "journal": True,
        "calendar_timetable": True,
        "activity_health": False,
        "cycle": False,
    }
    assert [spec.family for spec in CONSENT_FAMILIES] == list(ConsentFamily)
    # Sensitive families stay off out of the box.
    assert [spec.family for spec in CONSENT_FAMILIES if not spec.default_enabled] == [
        ConsentFamily.ACTIVITY_HEALTH,
        ConsentFamily.CYCLE,
    ]


def test_normalize_fills_missing_and_drops_unknown_keys():
    assert normalize_coach_sources(None) == DEFAULT_COACH_SOURCES
    assert normalize_coach_sources({}) == DEFAULT_COACH_SOURCES

    stored = {"journal": False, "cycle": True, "a_family_that_does_not_exist": True}
    assert normalize_coach_sources(stored) == {
        "journal": False,
        "calendar_timetable": True,
        "activity_health": False,
        "cycle": True,
    }


def test_allows_read_and_enabled_families():
    sources = {"journal": False, "calendar_timetable": True, "activity_health": False}
    assert not allows_read(sources, ConsentFamily.JOURNAL)
    assert allows_read(sources, ConsentFamily.CALENDAR_TIMETABLE)
    assert not allows_read(sources, ConsentFamily.ACTIVITY_HEALTH)
    assert enabled_families(sources) == [ConsentFamily.CALENDAR_TIMETABLE]


async def test_may_read_reads_the_stored_consent(db, sample_user):
    assert await may_read(db, sample_user.id, ConsentFamily.JOURNAL) is True
    assert await may_read(db, sample_user.id, ConsentFamily.ACTIVITY_HEALTH) is False

    settings = await get_or_create(db, sample_user.id)
    await update_settings(
        db, settings, {"coach_sources": {"journal": False, "activity_health": True}}
    )

    assert await may_read(db, sample_user.id, ConsentFamily.JOURNAL) is False
    assert await may_read(db, sample_user.id, ConsentFamily.ACTIVITY_HEALTH) is True


async def test_get_coach_sources_normalizes_a_partial_stored_map(db, sample_user):
    settings = await get_or_create(db, sample_user.id)
    settings.coach_sources = {"journal": False}
    await db.flush()

    assert await get_coach_sources(db, sample_user.id) == {
        "journal": False,
        "calendar_timetable": True,
        "activity_health": False,
        "cycle": False,
    }


async def test_switching_off_deletes_nothing_and_keeps_user_surfaces(db, sample_user):
    from app.domains.journal.service import get_entry, upsert_entry
    from app.domains.sleep.service import create_sleep_log, get_sleep_log

    entry = await upsert_entry(db, sample_user.id, date(2026, 8, 3), "A quiet, steady day.")
    sleep = await create_sleep_log(db, sample_user.id, {"date": date(2026, 8, 3)})

    settings = await get_or_create(db, sample_user.id)
    await update_settings(
        db,
        settings,
        {"coach_sources": {"journal": False, "activity_health": False}},
    )

    # The coach can no longer read those families...
    assert await may_read(db, sample_user.id, ConsentFamily.JOURNAL) is False
    assert await may_read(db, sample_user.id, ConsentFamily.ACTIVITY_HEALTH) is False

    # ...but the data is still stored and the user's own surfaces still read it.
    stored_entries = (
        await db.scalars(select(InputSource).where(InputSource.user_id == sample_user.id))
    ).all()
    stored_sleep = (
        await db.scalars(select(SleepLog).where(SleepLog.user_id == sample_user.id))
    ).all()
    assert [row.id for row in stored_entries] == [entry.id]
    assert [row.id for row in stored_sleep] == [sleep.id]

    assert (await get_entry(db, sample_user.id, date(2026, 8, 3))).id == entry.id
    assert (await get_sleep_log(db, sample_user.id, sleep.id)).id == sleep.id


async def test_switching_a_family_off_is_reversible(db, sample_user):
    settings = await get_or_create(db, sample_user.id)
    await update_settings(db, settings, {"coach_sources": {"activity_health": True}})
    assert await may_read(db, sample_user.id, ConsentFamily.ACTIVITY_HEALTH) is True

    await update_settings(db, settings, {"coach_sources": {"activity_health": False}})
    assert await may_read(db, sample_user.id, ConsentFamily.ACTIVITY_HEALTH) is False
