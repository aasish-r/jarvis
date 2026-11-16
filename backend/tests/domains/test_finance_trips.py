"""Home city and trips from the evidence (#361).

Synthetic data throughout: a Hyderabad owner, a Vizag drive and a Goa weekend
written for these tests, not real transactions.
"""

from datetime import date

import pytest

from app.domains.finance import service, trips

TODAY = date(2026, 11, 20)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    async def fake_today(db, user_id):
        return TODAY

    monkeypatch.setattr(service, "today", fake_today)


async def _spend(db, uid, day, merchant, place, amount=50_000, **extra):
    return await service.create_transaction(
        db,
        uid,
        {
            "occurred_on": day,
            "amount_minor": amount,
            "my_share_minor": amount,
            "direction": "expense",
            "merchant": merchant,
            "place": place,
            **extra,
        },
    )


async def _home(db, uid, n=6):
    for i in range(n):
        await _spend(db, uid, date(2026, 10, 1 + i), "Paradise Biryani", "Hyderabad")


async def _tags(db, row):
    await db.refresh(row)
    return list(row.tags or [])


async def _vizag_drive(db, uid):
    return {
        "toll1": await _spend(db, uid, date(2026, 11, 11), "Kovvuru Toll Plaza", "Kovvuru", 13_500),
        "toll2": await _spend(db, uid, date(2026, 11, 11), "Vempadu Toll Plaza", "Vempadu", 9_000),
        "hotel": await _spend(db, uid, date(2026, 11, 12), "Agoda Hotel", "Vizag", 800_000),
        "lunch": await _spend(db, uid, date(2026, 11, 13), "Dolphin Cafe", "Vizag", 120_000),
        "dinner": await _spend(db, uid, date(2026, 11, 14), "Nautilus", "Visakhapatnam", 90_000),
        "back": await _spend(
            db,
            uid,
            date(2026, 11, 15),
            "Singarenipalli Toll Plaza",
            "SingarenipalliTollPlaza",
            22_500,
        ),
    }


async def test_home_city_is_the_dominant_recent_spend_city(db, sample_user):
    uid = sample_user.id
    await _home(db, uid, 5)
    await _spend(db, uid, date(2026, 11, 2), "Cafe", "Bengaluru")
    assert await service.inferred_home_city(db, uid) == "Hyderabad"
    # The override wins, and "" clears it.
    await service.update_settings(db, uid, {"home_city": "bangalore"})
    assert (await service.get_settings(db, uid)).home_city == "Bengaluru"
    await service.update_settings(db, uid, {"home_city": ""})
    assert (await service.get_settings(db, uid)).home_city is None


async def test_old_spend_does_not_count_for_home(db, sample_user):
    uid = sample_user.id
    for i in range(5):
        await _spend(db, uid, date(2026, 5, 1 + i), "Old cafe", "Pune")
    await _spend(db, uid, date(2026, 11, 1), "Cafe", "Chennai")
    assert await service.inferred_home_city(db, uid) == "Chennai"


async def test_two_day_drive_with_tolls_is_one_trip_and_totals_match_the_tag(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    rows = await _vizag_drive(db, uid)
    for row in rows.values():
        assert await _tags(db, row) == ["vizag-trip"], row.merchant
    month = await service.month_cash_flow(db, uid, month="2026-11")
    trip = next(tag for tag in month.top_tags if tag.tag == "vizag-trip")
    assert (trip.first_on, trip.last_on) == (date(2026, 11, 11), date(2026, 11, 15))
    total = 13_500 + 9_000 + 800_000 + 120_000 + 90_000 + 22_500
    assert trip.spent_minor == total
    filtered = await service.list_transactions(db, uid, tag="vizag-trip")
    assert sum(row.my_share_minor for row in filtered) == total


async def test_single_day_away_is_not_a_trip(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    row = await _spend(db, uid, date(2026, 11, 8), "Cafe Coffee Day", "Bengaluru")
    await _spend(db, uid, date(2026, 11, 8), "Uber", "Bengaluru")
    assert await _tags(db, row) == []


async def test_a_hotel_night_makes_a_trip_on_its_own(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    hotel = await _spend(db, uid, date(2026, 11, 8), "Resort Palms", "Goa", 600_000)
    assert await _tags(db, hotel) == ["goa-trip"]


async def test_a_one_day_gap_does_not_break_a_trip_but_two_do(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    a = await _spend(db, uid, date(2026, 11, 3), "Cafe", "Pune")
    b = await _spend(db, uid, date(2026, 11, 5), "Cafe", "Pune")  # gap of one day
    c = await _spend(db, uid, date(2026, 11, 8), "Cafe", "Pune")  # gap of two: a lone day
    assert await _tags(db, a) == ["pune-trip"]
    assert await _tags(db, b) == ["pune-trip"]
    assert await _tags(db, c) == []


async def test_two_trips_to_one_city_get_distinct_tags(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    first = await _spend(db, uid, date(2026, 10, 10), "Hotel Bay", "Vizag", 500_000)
    later = await _spend(db, uid, date(2026, 11, 14), "Hotel Bay", "Vizag", 500_000)
    assert await _tags(db, first) == ["vizag-trip"]
    assert await _tags(db, later) == ["vizag-trip-nov-2026"]


async def test_home_rows_inside_the_window_are_not_tagged(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    rows = await _vizag_drive(db, uid)
    home_row = await _spend(db, uid, date(2026, 11, 13), "Milk", "Hyderabad")
    unplaced = await _spend(db, uid, date(2026, 11, 13), "Netflix", None)
    assert await _tags(db, home_row) == []
    assert await _tags(db, unplaced) == []
    assert await _tags(db, rows["hotel"]) == ["vizag-trip"]


async def test_owner_removing_the_tag_is_remembered(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    rows = await _vizag_drive(db, uid)
    lunch = rows["lunch"]
    await service.update_transaction(db, uid, lunch, {"tags": []})
    assert lunch.user_edited and lunch.trip_opt_out
    # Even if the row were released later, a recompute never puts it back.
    lunch.user_edited = False
    await service.update_transaction(db, uid, rows["dinner"], {"place": "Vizag"}, owner_edit=False)
    await service.retrip_owner(db, uid)
    assert await _tags(db, lunch) == []
    assert await _tags(db, rows["dinner"]) == ["vizag-trip"]


async def test_user_edited_rows_are_never_touched(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    mine = await _spend(
        db, uid, date(2026, 11, 12), "Dolphin Cafe", "Vizag", tags=["work"], user_edited=True
    )
    await _spend(db, uid, date(2026, 11, 11), "Hotel Bay", "Vizag", 500_000)
    await _spend(db, uid, date(2026, 11, 13), "Cafe", "Vizag")
    assert await _tags(db, mine) == ["work"]


async def test_recompute_is_idempotent_and_owner_tags_survive(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    hotel = await _spend(db, uid, date(2026, 11, 8), "Resort Palms", "Goa", 600_000, tags=["stay"])
    assert await _tags(db, hotel) == ["stay", "goa-trip"]
    assert await service.retrip_owner(db, uid) == 0
    assert await service.retrip_owner(db, uid) == 0
    assert await _tags(db, hotel) == ["stay", "goa-trip"]


async def test_changing_home_city_retags(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    rows = await _vizag_drive(db, uid)
    await service.update_settings(db, uid, {"home_city": "Visakhapatnam"})
    assert await _tags(db, rows["lunch"]) == []
    await service.update_settings(db, uid, {"home_city": ""})
    assert await _tags(db, rows["lunch"]) == ["vizag-trip"]


async def test_backfill_tags_rows_booked_before_trips_existed(db, sample_user):
    uid = sample_user.id
    await _home(db, uid)
    rows = await _vizag_drive(db, uid)
    # Simulate the deploy: the ledger holds placed rows with no trip tags yet.
    for row in rows.values():
        row.tags = []
    await db.flush()
    assert await service.retrip_owner(db, uid) == len(rows)
    for row in rows.values():
        assert await _tags(db, row) == ["vizag-trip"]
        assert not row.user_edited


def test_trip_tag_pattern():
    assert trips.is_trip_tag("vizag-trip")
    assert trips.is_trip_tag("vizag-trip-nov-2026")
    assert not trips.is_trip_tag("trip")
    assert not trips.is_trip_tag("tripwire")
