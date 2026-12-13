"""Condition and Cycle cards on the Health page, owner and shared (#555 T3).

AC4 (conditions, cycle), AC13, AC14 and AC16, proven through ``GET /api/health/page``.
"""

import json
from datetime import date, timedelta

import pytest

from app.domains.health.access import grant_active_health_access, revoke_health_member
from app.domains.health.models import HealthIssue, HealthOccurrence, MenstrualCycle, VisitBrief
from app.domains.profiles.models import UserProfile
from app.health_page import router as page_router

TODAY = date(2026, 12, 2)  # a Wednesday; its week starts Mon Nov 30
HIDDEN_NOTE = "private-note-text"
HIDDEN_EXCERPT = "private-journal-excerpt"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    async def _today(db, user_id):
        return TODAY

    monkeypatch.setattr(page_router, "today", _today)


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _page(client, headers, owner_id: str | None = None):
    params = {"profile_user_id": owner_id} if owner_id else None
    response = await client.get("/api/health/page", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _issue(user_id: str, name: str, *, domain="physical", status="open", **extra) -> HealthIssue:
    return HealthIssue(
        user_id=user_id,
        domain=domain,
        display_name=name,
        normalized_name=name.casefold(),
        primary_category="Pain" if domain == "physical" else "Other",
        status=status,
        **extra,
    )


def _episode(user_id: str, issue: HealthIssue, start: date, severity: int | None = None):
    return HealthOccurrence(
        user_id=user_id,
        issue_id=issue.id,
        start_date=start,
        severity=severity,
        source_type="journal",
        note=HIDDEN_NOTE,
        source_excerpt=HIDDEN_EXCERPT,
    )


async def _seed_record(db, user_id: str) -> dict[str, HealthIssue]:
    """Back pain rising this week, a quiet Mind condition, a resolved one, a merged
    one, and an open issue with no episodes at all."""
    back = _issue(user_id, "Lower-back pain")
    anxiety = _issue(user_id, "Anxiety", domain="mental")
    knee = _issue(user_id, "Knee ache", status="resolved", resolved_at=date(2026, 10, 1))
    sciatica = _issue(user_id, "Sciatica")
    empty = _issue(user_id, "Itchy eyes")
    db.add_all([back, anxiety, knee, sciatica, empty])
    await db.flush()
    sciatica.merged_into_id = back.id
    db.add_all(
        [
            _episode(user_id, back, date(2026, 12, 1), 7),  # this week
            _episode(user_id, back, date(2026, 12, 2), 4),  # this week
            _episode(user_id, back, date(2026, 11, 25), 5),  # last week
            _episode(user_id, sciatica, date(2026, 11, 2), 8),  # merged into back pain
            _episode(user_id, back, date(2026, 6, 1), 9),  # older than 13 weeks
            _episode(user_id, back, date(2026, 12, 9), 3),  # future-dated: ignored
            _episode(user_id, anxiety, date(2026, 8, 1), 6),  # before the window
            _episode(user_id, knee, date(2026, 9, 20), 5),
        ]
    )
    await db.flush()
    return {"back": back, "anxiety": anxiety, "knee": knee, "sciatica": sciatica, "empty": empty}


def _cards(body) -> dict[str, dict]:
    return {card["key"]: card for card in body["cards"]}


async def _seed_cycles(db, user_id: str, starts: list[date]) -> None:
    db.add_all(
        MenstrualCycle(
            user_id=user_id,
            source_record_id=f"{user_id}-{start.isoformat()}",
            start_date=start,
            end_date=start + timedelta(days=4),
        )
        for start in starts
    )
    await db.flush()


# Seven starts give six cycle lengths: 28, 30, 27, 29, 28, 26; the last start is Nov 20.
CYCLE_STARTS = [
    date(2026, 5, 22),
    date(2026, 6, 19),
    date(2026, 7, 19),
    date(2026, 8, 15),
    date(2026, 9, 13),
    date(2026, 10, 11),
    date(2026, 11, 6),
]


async def test_owner_sees_one_card_per_open_condition(client, db):
    headers, owner_id = await _register(client, "cond-owner@example.com")
    issues = await _seed_record(db, owner_id)

    body = await _page(client, headers)
    cards = _cards(body)

    back = cards[f"condition:{issues['back'].id}"]
    anxiety = cards[f"condition:{issues['anxiety'].id}"]
    assert set(cards) == {back["key"], anxiety["key"]}  # no merged, resolved or empty card
    assert [r["title"] for r in body["resolved"]] == ["Knee ache"]

    assert back["kind"] == "condition" and back["chip"] == "Body"
    assert anxiety["chip"] == "Mind"
    assert back["title"] == "Lower-back pain"
    assert back["value"] == "2 this week"
    assert back["needs_attention"] is True
    assert back["last_activity"] == "2026-12-02"
    assert back["empty_line"] is None
    assert back["sentence"] == (
        "2 episodes this week against 1 last week; severity usually 6 of 10, at worst 8."
    )

    chart = back["chart"]
    assert chart["form"] == "weekly_bars" and chart["range_label"] == "13 weeks"
    assert len(chart["points"]) == 13
    assert chart["points"][0]["x"] == "2026-09-07"
    assert chart["points"][-1] == {
        "x": "2026-11-30",
        "y": 2.0,
        "row": None,
        "col": None,
        "highlight": True,
    }
    assert [point["y"] for point in chart["points"]][-6:] == [0, 1, 0, 0, 1, 2]
    assert back["footer"] == [
        {"text": "Last episode Dec 2", "link": None},
        {"text": "Episodes ▾", "link": f"episodes:{issues['back'].id}"},
    ]

    assert anxiety["value"] == "None this week"
    assert anxiety["needs_attention"] is False
    assert anxiety["sentence"] == "No episodes in 13 weeks; the last was on Aug 1."
    assert anxiety["empty_line"] == "No episodes this week. Tell Jarvis if it flares up."

    assert body["needs_attention"] == [
        {
            "text": "Lower-back pain: 2 episodes this week, 1 last week",
            "card_key": back["key"],
            "brief_id": None,
        }
    ]
    assert body["day_one"] is False
    text = json.dumps(body)
    assert HIDDEN_NOTE not in text and HIDDEN_EXCERPT not in text
    assert "cycle" not in text.lower()  # AC16: no cycle data, no Cycle wording


async def test_condition_footer_opens_its_visit_brief(client, db):
    headers, owner_id = await _register(client, "cond-brief@example.com")
    issues = await _seed_record(db, owner_id)
    older = VisitBrief(
        user_id=owner_id,
        domain="physical",
        date_from=date(2026, 9, 1),
        date_to=date(2026, 9, 30),
        issue_ids=[issues["back"].id],
    )
    upcoming = VisitBrief(
        user_id=owner_id,
        domain="combined",
        appointment_date=date(2026, 12, 4),
        date_from=date(2026, 9, 1),
        date_to=date(2026, 12, 1),
        # Written against the issue that was later merged: it still covers back pain.
        issue_ids=[issues["sciatica"].id],
    )
    db.add_all([older, upcoming])
    await db.flush()

    body = await _page(client, headers)
    back = _cards(body)[f"condition:{issues['back'].id}"]
    assert back["footer"][-1] == {
        "text": "Visit brief · Fri Dec 4",
        "link": f"visit_brief:{upcoming.id}",
    }
    assert {
        "text": "Visit for Lower-back pain on Fri Dec 4",
        "card_key": back["key"],
        "brief_id": upcoming.id,
    } in body["needs_attention"]
    anxiety = _cards(body)[f"condition:{issues['anxiety'].id}"]
    # No brief covers anxiety: its only link is Episodes ▾.
    assert [item["link"] for item in anxiety["footer"]] == [
        None,
        f"episodes:{issues['anxiety'].id}",
    ]


async def test_cycle_card_comes_from_imported_data_not_the_sex_field(client, db):
    headers, owner_id = await _register(client, "cycle-owner@example.com")
    db.add(UserProfile(user_id=owner_id, sex_at_birth="male"))
    await _seed_cycles(db, owner_id, [*CYCLE_STARTS, date(2026, 11, 20)])

    body = await _page(client, headers)
    cycle = _cards(body)["cycle"]
    # Eight starts give seven lengths; the card shows the last six.
    lengths = [point["y"] for point in cycle["chart"]["points"]]
    assert lengths == [30, 27, 29, 28, 26, 14]
    assert cycle["kind"] == "cycle" and cycle["title"] == "Cycle"
    assert cycle["value"] == "Day 13"
    assert cycle["chart"]["form"] == "cycle_lengths"
    assert cycle["chart"]["range_label"] == "Last 6 cycles"
    assert cycle["sentence"] == (
        "Next period likely Dec 4–Dec 20, from your last 6 cycles (14–30 days)."
    )
    assert {"text": "Cycle day 13", "card_key": "cycle"} in body["today"]


async def test_cycle_estimate_from_regular_cycles(client, db):
    headers, owner_id = await _register(client, "cycle-regular@example.com")
    await _seed_cycles(db, owner_id, CYCLE_STARTS)

    cycle = _cards(await _page(client, headers))["cycle"]
    assert [point["y"] for point in cycle["chart"]["points"]] == [28, 30, 27, 29, 28, 26]
    assert cycle["value"] == "Day 27"
    assert cycle["sentence"] == (
        "Next period likely Dec 2–Dec 6, from your last 6 cycles (26–30 days)."
    )


async def test_single_import_shows_day_and_says_what_is_missing(client, db):
    headers, owner_id = await _register(client, "cycle-one@example.com")
    await _seed_cycles(db, owner_id, [date(2026, 11, 25)])

    cycle = _cards(await _page(client, headers))["cycle"]
    assert cycle["value"] == "Day 8"
    assert cycle["chart"]["points"] == []
    assert "estimate" in cycle["sentence"]


async def test_shared_viewer_sees_conditions_and_cycle_only_with_period_access(client, db):
    owner_headers, owner_id = await _register(client, "share-owner@example.com")
    viewer_headers, viewer_id = await _register(client, "share-viewer@example.com")
    contributor_headers, contributor_id = await _register(client, "share-contrib@example.com")
    manager_headers, manager_id = await _register(client, "share-manager@example.com")
    issues = await _seed_record(db, owner_id)
    await _seed_cycles(db, owner_id, CYCLE_STARTS)
    brief = VisitBrief(
        user_id=owner_id,
        domain="physical",
        appointment_date=date(2026, 12, 7),
        date_from=date(2026, 11, 1),
        date_to=date(2026, 12, 1),
        issue_ids=[issues["back"].id],
    )
    db.add(brief)
    await grant_active_health_access(db, owner_id, viewer_id, "viewer", "viewer")
    await grant_active_health_access(db, owner_id, contributor_id, "contributor", "none")
    await grant_active_health_access(db, owner_id, manager_id, "manager", "none")
    await db.commit()
    condition_keys = {f"condition:{issues['back'].id}", f"condition:{issues['anxiety'].id}"}

    # A viewer with period access: condition cards and the Cycle card, nothing else.
    viewer = await _page(client, viewer_headers, owner_id)
    assert viewer["is_owner"] is False
    assert set(_cards(viewer)) == condition_keys | {"cycle"}
    assert [r["title"] for r in viewer["resolved"]] == ["Knee ache"]
    # Briefs open only for the owner or a manager, so a viewer's condition footer links
    # only to Episodes ▾ (AC25: the list opens for a viewer; the client hides the writes).
    for card in viewer["cards"]:
        links = [item["link"] for item in card["footer"] if item["link"]]
        if card["kind"] == "condition":
            assert links == [f"episodes:{card['key'].removeprefix('condition:')}"]
        else:
            assert links == []
        assert card["empty_line"] is None
    assert all(row["brief_id"] is None for row in viewer["needs_attention"])
    text = json.dumps(viewer)
    assert HIDDEN_NOTE not in text and HIDDEN_EXCERPT not in text

    # A contributor without period access: no Cycle card and no cycle wording at all.
    contributor = await _page(client, contributor_headers, owner_id)
    assert set(_cards(contributor)) == condition_keys
    assert "cycle" not in json.dumps(contributor).lower()

    # A manager may open the brief, so the footer leads to it.
    manager = await _page(client, manager_headers, owner_id)
    back = _cards(manager)[f"condition:{issues['back'].id}"]
    assert back["footer"][-1]["link"] == f"visit_brief:{brief.id}"
    assert "cycle" not in json.dumps(manager).lower()

    # The owner still sees everything, including the cycle.
    assert "cycle" in _cards(await _page(client, owner_headers))

    # A revoked grant reads nothing.
    await revoke_health_member(db, owner_id, viewer_id)
    await db.commit()
    revoked = await client.get(
        "/api/health/page", headers=viewer_headers, params={"profile_user_id": owner_id}
    )
    assert revoked.status_code == 404


async def test_no_condition_data_means_no_condition_cards(client, db):
    headers, owner_id = await _register(client, "cond-empty@example.com")
    db.add(_issue(owner_id, "Never logged"))
    await db.flush()

    body = await _page(client, headers)
    assert body["cards"] == [] and body["resolved"] == [] and body["needs_attention"] == []
