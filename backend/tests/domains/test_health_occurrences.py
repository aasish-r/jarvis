from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from sqlalchemy import select

from app.ai.schemas import ExtractedItem
from app.core.models import InputSource, User
from app.domains.health.constants import infer_health_category
from app.domains.health.models import HealthIssue, HealthOccurrence
from app.domains.health.occurrence_router import router
from app.domains.health.schemas import HealthQuickAddExtraction, VisitBriefCreate
from app.domains.health.similarity import resolve_relative_duration
from app.domains.suggestions.models import Suggestion
from app.main import app

if not any(getattr(route, "path", None) == "/api/health/occurrences" for route in app.routes):
    app.include_router(router)


@pytest.fixture
async def auth_headers(client):
    response = await client.post(
        "/api/auth/register", json={"email": "health@e.com", "password": "p", "name": "Health"}
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def create_direct_issue(client, auth_headers, name, **extra):
    response = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={
            "domain": "physical",
            "issue_name": name,
            "start_date": "2026-07-25",
            **extra,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_direct_log_creates_issue_and_occurrence(client, auth_headers):
    response = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={
            "domain": "physical",
            "issue_name": "  Swollen   legs ",
            "category": "Other",
            "start_date": "2026-07-25",
            "severity": 6,
        },
    )
    assert response.status_code == 201
    assert response.json()["issue"]["display_name"] == "Swollen legs"
    assert response.json()["occurrence"]["source_type"] == "direct"


async def test_high_confidence_health_item_saves_factual_journal_occurrence(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="My legs were swollen after trekking",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    outcome = await materialize_or_stage_extracted_item(
        db,
        sample_user.id,
        ExtractedItem(
            type="physical_health_issue",
            body_text="My legs were swollen after trekking",
            parsed_data={
                "domain": "physical",
                "issue_name": "Swollen legs",
                "start_date": "2026-09-01",
                "severity": 6,
                "user_context": "after trekking",
                "source_excerpt": "my legs were swollen after trekking",
                "diagnosis": "DVT",
            },
            confidence=0.70,
        ),
        source.id,
    )

    assert outcome.saved is True
    assert outcome.record_summary == {"table": "health_occurrences", "id": outcome.record.id}
    occurrence = await db.get(HealthOccurrence, outcome.record.id)
    assert occurrence.user_id == sample_user.id
    assert occurrence.recorded_by_user_id == sample_user.id
    assert occurrence.source_type == "journal"
    assert occurrence.source_journal_id == source.id
    assert occurrence.source_suggestion_id is None
    assert occurrence.source_excerpt == "my legs were swollen after trekking"
    assert occurrence.user_context == "after trekking"
    assert await db.scalar(select(Suggestion)) is None


async def test_health_materialization_rejects_foreign_journal_source(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    other = User(email="other-health@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    source = InputSource(
        user_id=other.id,
        type="journal",
        content="Headache",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    with pytest.raises(LookupError, match="Input source not found"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="physical_health_issue",
                body_text="Headache",
                parsed_data={"domain": "physical", "issue_name": "Headache"},
                confidence=0.90,
            ),
            source.id,
        )

    assert await db.scalar(select(HealthOccurrence)) is None
    assert await db.scalar(select(Suggestion)) is None


async def test_invalid_low_confidence_health_item_is_not_staged(db, sample_user):
    from app.domains.suggestions.service import materialize_or_stage_extracted_item

    source = InputSource(
        user_id=sample_user.id,
        type="journal",
        content="Something felt wrong",
        date=date(2026, 9, 3),
    )
    db.add(source)
    await db.flush()

    with pytest.raises(ValueError, match="issue_name"):
        await materialize_or_stage_extracted_item(
            db,
            sample_user.id,
            ExtractedItem(
                type="physical_health_issue",
                body_text="Something felt wrong",
                parsed_data={"domain": "physical"},
                confidence=0.69,
            ),
            source.id,
        )

    assert await db.scalar(select(HealthOccurrence)) is None
    assert await db.scalar(select(Suggestion)) is None


async def test_contributor_creates_an_owner_occurrence_with_author_attribution(client):
    owner = await client.post(
        "/api/auth/register", json={"email": "owner@example.com", "password": "p", "name": "Owner"}
    )
    member = await client.post(
        "/api/auth/register",
        json={"email": "member@example.com", "password": "p", "name": "Member"},
    )
    owner_headers = {"Authorization": f"Bearer {owner.json()['token']}"}
    member_headers = {"Authorization": f"Bearer {member.json()['token']}"}
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "member@example.com", "role": "contributor"},
    )
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=member_headers
    )

    response = await client.post(
        "/api/health/occurrences",
        headers=member_headers,
        params={"profile_user_id": owner.json()["user"]["id"]},
        json={"domain": "physical", "issue_name": "Headache", "start_date": "2026-09-01"},
    )

    assert response.status_code == 201, response.text
    assert response.json()["occurrence"]["recorded_by"]["name"] == "Member"


def test_health_category_inference_reuses_or_creates_category():
    assert infer_health_category("physical", "Migraine", []) == "Pain"
    assert infer_health_category("mental", "Derealization", []) == "Derealization"


def test_issue_lifecycle_defaults_and_combined_brief_scope():
    issue = HealthIssue(
        user_id="user",
        domain="physical",
        display_name="Headache",
        normalized_name="headache",
        primary_category="Pain",
    )

    assert issue.status == "open"
    assert issue.resolved_at is None
    assert (
        VisitBriefCreate(
            domain="combined",
            date_from=date(2026, 7, 1),
            date_to=date(2026, 7, 31),
            issue_ids=["issue"],
        ).domain
        == "combined"
    )


def test_lifecycle_downgrade_refuses_combined_visit_briefs(monkeypatch):
    migration_path = (
        Path(__file__).parents[2] / "alembic/versions/2026_07_30_whole_health_open_issues.py"
    )
    spec = spec_from_file_location("whole_health_open_issues", migration_path)
    assert spec and spec.loader
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    class Result:
        def scalar(self):
            return 1

    class Bind:
        def execute(self, statement):
            assert "domain = 'combined'" in str(statement)
            return Result()

    bind = Bind()
    monkeypatch.setattr(migration.op, "get_bind", lambda: bind)

    with pytest.raises(RuntimeError, match="combined Visit Briefs exist"):
        migration.downgrade()


def test_lifecycle_downgrade_refuses_resolved_issues(monkeypatch):
    migration_path = (
        Path(__file__).parents[2] / "alembic/versions/2026_07_30_whole_health_open_issues.py"
    )
    spec = spec_from_file_location("whole_health_open_issues", migration_path)
    assert spec and spec.loader
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    class Result:
        def __init__(self, value):
            self.value = value

        def scalar(self):
            return self.value

    class Bind:
        def __init__(self):
            self.results = iter((None, 1))

        def execute(self, statement):
            if "health_issues" in str(statement):
                assert "resolved_at IS NOT NULL" in str(statement)
            return Result(next(self.results))

    bind = Bind()
    monkeypatch.setattr(migration.op, "get_bind", lambda: bind)

    with pytest.raises(RuntimeError, match="resolved health issues exist"):
        migration.downgrade()


async def test_direct_log_infers_category_without_fixed_payload(client, auth_headers):
    response = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={"domain": "physical", "issue_name": "Migraine", "start_date": "2026-07-25"},
    )
    assert response.status_code == 201
    assert response.json()["issue"]["primary_category"] == "Pain"


async def test_exact_case_whitespace_match_auto_attaches(client, auth_headers):
    first = await create_direct_issue(client, auth_headers, "Swollen legs")
    second = await create_direct_issue(client, auth_headers, " swollen   LEGS ")
    assert second["issue"]["id"] == first["issue"]["id"]


async def test_quick_add_does_not_reuse_a_resolved_exact_issue(client, auth_headers, db):
    resolved = await create_direct_issue(client, auth_headers, "Headache")
    issue = await db.get(HealthIssue, resolved["issue"]["id"])
    issue.status = "resolved"
    issue.resolved_at = date(2026, 7, 30)
    await db.flush()

    logged_again = await create_direct_issue(client, auth_headers, " headache ")

    assert logged_again["issue"]["id"] != resolved["issue"]["id"]
    assert logged_again["issue"]["status"] == "open"


async def test_no_substring_match_auto_attaches(client, auth_headers):
    first = await create_direct_issue(client, auth_headers, "Headache")
    second = await create_direct_issue(
        client, auth_headers, "Headaches", merge_resolution="separate"
    )
    assert second["issue"]["id"] != first["issue"]["id"]


async def test_quick_add_auto_merges_a_high_confidence_match(client, auth_headers, monkeypatch):
    from app.domains.health.schemas import HealthIssueMatchDecision

    destination = await create_direct_issue(client, auth_headers, "Headache")

    async def judge(*_args):
        return HealthIssueMatchDecision(
            action="auto_merge", candidate_issue_id=destination["issue"]["id"]
        )

    monkeypatch.setattr("app.domains.health.occurrences.assess_health_similarity", judge)
    response = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={"domain": "physical", "issue_name": "Tension headache", "start_date": "2026-07-25"},
    )

    assert response.status_code == 201
    assert response.json()["status"] == "saved"
    assert response.json()["issue"]["id"] == destination["issue"]["id"]
    assert response.json()["merge"] is not None


async def test_quick_add_returns_a_candidate_without_writing_for_an_uncertain_match(
    client, auth_headers, monkeypatch
):
    from app.domains.health.schemas import HealthIssueMatchDecision

    destination = await create_direct_issue(client, auth_headers, "Headache")

    async def judge(*_args):
        return HealthIssueMatchDecision(
            action="review", candidate_issue_id=destination["issue"]["id"]
        )

    monkeypatch.setattr("app.domains.health.occurrences.assess_health_similarity", judge)
    response = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={"domain": "physical", "issue_name": "Head pressure", "start_date": "2026-07-25"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "review",
        "candidate": {"id": destination["issue"]["id"], "display_name": "Headache"},
    }
    issues = await client.get(
        "/api/health/issues", headers=auth_headers, params={"domain": "physical"}
    )
    assert [issue["display_name"] for issue in issues.json()] == ["Headache"]


async def test_patch_and_delete_are_user_scoped(client, auth_headers):
    created = await create_direct_issue(client, auth_headers, "Headache")
    occurrence_id = created["occurrence"]["id"]
    response = await client.patch(
        f"/api/health/occurrences/{occurrence_id}",
        headers=auth_headers,
        json={"severity": 8},
    )
    assert response.status_code == 200
    assert response.json()["severity"] == 8
    response = await client.delete(f"/api/health/occurrences/{occurrence_id}", headers=auth_headers)
    assert response.status_code == 204
    detail = await client.get(f"/api/health/issues/{created['issue']['id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["occurrences"] == []


async def test_detail_keeps_merged_source_occurrences_visible(client, auth_headers, db):
    destination = await create_direct_issue(client, auth_headers, "Headache")
    source = await create_direct_issue(
        client, auth_headers, "Migraine", merge_resolution="separate"
    )
    source_issue = (
        await db.execute(select(HealthIssue).where(HealthIssue.id == source["issue"]["id"]))
    ).scalar_one()
    source_issue.merged_into_id = destination["issue"]["id"]
    await db.flush()

    detail = await client.get(
        f"/api/health/issues/{destination['issue']['id']}", headers=auth_headers
    )

    assert detail.status_code == 200
    assert {item["id"] for item in detail.json()["occurrences"]} == {
        destination["occurrence"]["id"],
        source["occurrence"]["id"],
    }


async def test_merged_source_occurrence_rejects_patch_and_delete(client, auth_headers, db):
    destination = await create_direct_issue(client, auth_headers, "Headache")
    source = await create_direct_issue(
        client, auth_headers, "Migraine", merge_resolution="separate"
    )
    source_issue = (
        await db.execute(select(HealthIssue).where(HealthIssue.id == source["issue"]["id"]))
    ).scalar_one()
    source_issue.merged_into_id = destination["issue"]["id"]
    await db.flush()

    patched = await client.patch(
        f"/api/health/occurrences/{source['occurrence']['id']}",
        headers=auth_headers,
        json={"severity": 8},
    )
    deleted = await client.delete(
        f"/api/health/occurrences/{source['occurrence']['id']}", headers=auth_headers
    )

    assert patched.status_code == 409
    assert deleted.status_code == 409


async def test_issue_lifecycle_is_owned_and_filters_history(client, auth_headers, db, monkeypatch):
    created = await create_direct_issue(client, auth_headers, "Headache")
    issue_id = created["issue"]["id"]

    async def user_today(*_args):
        return date(2026, 7, 30)

    monkeypatch.setattr("app.domains.health.occurrence_router.today", user_today)
    resolved = await client.post(f"/api/health/issues/{issue_id}/resolve", headers=auth_headers)

    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"] == "2026-07-30"
    assert (
        await client.get("/api/health/issues", headers=auth_headers, params={"domain": "physical"})
    ).json() == []
    assert (
        await client.get(
            "/api/health/issues",
            headers=auth_headers,
            params={"domain": "physical", "status": "resolved"},
        )
    ).json()[0]["id"] == issue_id
    assert (
        await client.get(
            "/api/health/issues",
            headers=auth_headers,
            params={"domain": "physical", "status": "all"},
        )
    ).json()[0]["id"] == issue_id

    reopened = await client.post(f"/api/health/issues/{issue_id}/reopen", headers=auth_headers)
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "open"
    assert reopened.json()["resolved_at"] is None

    foreign = await client.post(
        "/api/auth/register", json={"email": "other@e.com", "password": "p", "name": "Other"}
    )
    foreign_headers = {"Authorization": f"Bearer {foreign.json()['token']}"}
    assert (
        await client.post(f"/api/health/issues/{issue_id}/resolve", headers=foreign_headers)
    ).status_code == 404

    merged = await create_direct_issue(
        client, auth_headers, "Migraine", merge_resolution="separate"
    )
    merged_issue = await db.get(HealthIssue, merged["issue"]["id"])
    merged_issue.merged_into_id = issue_id
    await db.flush()
    assert (
        await client.post(
            f"/api/health/issues/{merged['issue']['id']}/resolve", headers=auth_headers
        )
    ).status_code == 409


async def test_timeline_is_owned_and_includes_overlapping_physical_and_mental_records(
    client, auth_headers
):
    physical = await create_direct_issue(
        client,
        auth_headers,
        "Headache",
        start_date="2026-06-30",
        end_date="2026-07-02",
        severity=6,
        user_context="after a late night",
    )
    mental = await client.post(
        "/api/health/occurrences",
        headers=auth_headers,
        json={
            "domain": "mental",
            "issue_name": "Anxiety",
            "start_date": "2026-07-15",
            "severity": 4,
        },
    )
    assert mental.status_code == 201

    timeline = await client.get(
        "/api/health/timeline",
        headers=auth_headers,
        params={"date_from": "2026-07-01", "date_to": "2026-07-31"},
    )

    assert timeline.status_code == 200
    assert {row["domain"] for row in timeline.json()} == {"physical", "mental"}
    assert timeline.json()[0]["recorded_by"]["name"] == "Health"
    assert timeline.json()[0] == {
        "item_type": "occurrence",
        "occurrence_id": physical["occurrence"]["id"],
        "issue_id": physical["issue"]["id"],
        "issue_name": "Headache",
        "domain": "physical",
        "start_date": "2026-06-30",
        "end_date": "2026-07-02",
        "severity": 6,
        "context": "after a late night",
        "issue_status": "open",
        "recorded_by": timeline.json()[0]["recorded_by"],
        "cycle_timing": None,
    }
    assert (
        await client.get(
            "/api/health/timeline",
            headers=auth_headers,
            params={"date_from": "2026-07-31", "date_to": "2026-07-01"},
        )
    ).status_code == 422


async def test_timeline_defaults_to_open_occurrences_and_period_span(client, auth_headers, db):
    from app.core.models import User
    from app.domains.health.models import MenstrualCycle

    owner = await db.scalar(select(User).where(User.email == "health@e.com"))
    db.add(
        MenstrualCycle(
            user_id=owner.id,
            source_kind="health_connect",
            source_record_id="period-timeline",
            start_date=date(2026, 9, 1),
        )
    )
    created = await create_direct_issue(client, auth_headers, "Headache", start_date="2026-09-02")
    resolved = await create_direct_issue(
        client, auth_headers, "Migraine", start_date="2026-09-03", merge_resolution="separate"
    )
    issue = await db.get(HealthIssue, resolved["issue"]["id"])
    issue.status = "resolved"
    issue.resolved_at = date(2026, 9, 3)
    await db.flush()

    timeline = await client.get(
        "/api/health/timeline",
        headers=auth_headers,
        params={"date_from": "2026-09-01", "date_to": "2026-09-30"},
    )

    assert timeline.status_code == 200, timeline.text
    assert {item["item_type"] for item in timeline.json()} == {"occurrence", "period"}
    assert all(
        item.get("issue_status") != "resolved"
        for item in timeline.json()
        if item["item_type"] == "occurrence"
    )
    occurrence_items = [item for item in timeline.json() if item["item_type"] == "occurrence"]
    assert occurrence_items[0]["occurrence_id"] == created["occurrence"]["id"]


async def test_blank_exact_match_is_invalid(client, auth_headers):
    response = await client.get(
        "/api/health/issues/match?domain=physical&name=%20%20", headers=auth_headers
    )

    assert response.status_code == 422


async def test_occurrence_mutations_are_exercisable_below_http(db, sample_user):
    from app.domains.health.schemas import HealthOccurrenceUpdate
    from app.domains.health.service import delete_occurrence, update_occurrence

    issue = HealthIssue(
        user_id=sample_user.id,
        domain="physical",
        display_name="Headache",
        normalized_name="headache",
        primary_category="Pain",
    )
    db.add(issue)
    await db.flush()
    occurrence = HealthOccurrence(
        user_id=sample_user.id,
        recorded_by_user_id=sample_user.id,
        issue_id=issue.id,
        start_date=date(2026, 7, 25),
        source_type="direct",
    )
    db.add(occurrence)
    await db.flush()

    updated = await update_occurrence(
        db,
        owner_id=sample_user.id,
        occurrence_id=occurrence.id,
        payload=HealthOccurrenceUpdate(severity=8),
    )
    assert updated.severity == 8

    await delete_occurrence(db, owner_id=sample_user.id, occurrence_id=occurrence.id)
    assert await db.get(HealthOccurrence, occurrence.id) is None


async def test_quick_add_extracts_editable_fields(client, auth_headers, monkeypatch):
    async def extract(*_args, **_kwargs):
        return {
            "issue_name": "Leg swelling",
            "category": "physical",
            "body_area": "legs",
            "user_context": "after workout",
        }

    monkeypatch.setattr(
        "app.domains.health.occurrence_router.extract_health_quick_add", extract, raising=False
    )
    response = await client.post(
        "/api/health/occurrences/extract",
        headers=auth_headers,
        json={"domain": "physical", "text": "Legs swelling after workout"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "issue_name": "Leg swelling",
        "body_area": "legs",
        "user_context": "after workout",
        "category": None,
        "start_date": None,
        "end_date": None,
        "time_of_day": None,
        "duration_text": None,
        "severity": None,
        "impact": None,
        "accompanying": None,
        "things_tried": None,
        "reported_response": None,
        "note": None,
    }


def test_quick_add_resolves_ongoing_day_duration_to_start_date():
    extracted = resolve_relative_duration(
        HealthQuickAddExtraction(issue_name="Leg swelling", duration_text="since 2 days"),
        observed_on=date(2026, 7, 28),
    )

    assert extracted.start_date == date(2026, 7, 26)
    assert extracted.end_date is None
    assert extracted.duration_text is None
