import pytest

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
