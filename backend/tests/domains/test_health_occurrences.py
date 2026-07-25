import pytest
from sqlalchemy import select

from app.domains.health.models import HealthIssue
from app.domains.health.occurrence_router import router
from app.main import app

if not any(route.path == "/api/health/occurrences" for route in app.routes):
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


async def test_exact_case_whitespace_match_auto_attaches(client, auth_headers):
    first = await create_direct_issue(client, auth_headers, "Swollen legs")
    second = await create_direct_issue(client, auth_headers, " swollen   LEGS ")
    assert second["issue"]["id"] == first["issue"]["id"]


async def test_no_substring_match_auto_attaches(client, auth_headers):
    first = await create_direct_issue(client, auth_headers, "Headache")
    second = await create_direct_issue(client, auth_headers, "Headaches")
    assert second["issue"]["id"] != first["issue"]["id"]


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
    source = await create_direct_issue(client, auth_headers, "Migraine")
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
    source = await create_direct_issue(client, auth_headers, "Migraine")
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


async def test_blank_exact_match_is_invalid(client, auth_headers):
    response = await client.get(
        "/api/health/issues/match?domain=physical&name=%20%20", headers=auth_headers
    )

    assert response.status_code == 422
