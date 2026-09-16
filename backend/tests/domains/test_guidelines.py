"""End-to-end tests for the text-first guidelines domain."""

import pytest

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "guideline@example.com",
            "password": _TEST_PASSWORD,
            "name": "Test",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_create_guideline_with_text(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "Sleep by 12:00 AM",
            "is_hard": True,
            "dow_mask": "MTWTF--",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["kind"] == "generic"
    assert body["text"] == "Sleep by 12:00 AM"
    assert body["is_hard"] is True
    assert body["dow_mask"] == "MTWTF--"
    assert body["status"] == "active"


async def test_create_guideline_requires_text(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "is_hard": False,
            "dow_mask": "MTWTFSS",
        },
    )
    assert res.status_code == 422


async def test_create_guideline_rejects_legacy_kind_params_payload(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "generic",
            "params": {"kind": "generic", "text": "Legacy payload"},
            "is_hard": False,
            "dow_mask": "MTWTFSS",
        },
    )
    assert res.status_code == 422


async def test_patch_guideline_text_and_hardness(client, auth_and_user):
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "Drink 3L of water daily",
            "dow_mask": "MTWTFSS",
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    patched = await client.patch(
        f"/api/guidelines/{g_id}",
        headers=headers,
        json={
            "text": "Drink 2.5L of water daily",
            "is_hard": True,
        },
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["text"] == "Drink 2.5L of water daily"
    assert body["is_hard"] is True


async def test_patch_guideline_rejects_legacy_kind_params_payload(client, auth_and_user):
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "Keep lunch protected",
            "dow_mask": "MTWTFSS",
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    patched = await client.patch(
        f"/api/guidelines/{g_id}",
        headers=headers,
        json={
            "kind": "generic",
            "params": {"kind": "generic", "text": "Legacy patch"},
        },
    )
    assert patched.status_code == 422


async def test_invalid_dow_mask_rejected(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "No meetings before 9 AM",
            "dow_mask": "MWXTF--",
        },
    )
    assert res.status_code == 422


async def test_archive_removes_guideline_from_active_list(client, auth_and_user):
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "Protect lunch",
            "dow_mask": "MTWTFSS",
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    deleted = await client.delete(f"/api/guidelines/{g_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text

    active = await client.get("/api/guidelines?status=active", headers=headers)
    assert active.status_code == 200
    assert active.json() == []

    archived = await client.get("/api/guidelines?status=archived", headers=headers)
    assert archived.status_code == 200
    assert len(archived.json()) == 1
    assert archived.json()[0]["status"] == "archived"


async def test_create_guideline_declares_guidelines_effect(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={"text": "Declare the effect", "dow_mask": "MTWTFSS"},
    )
    assert res.status_code == 200, res.text
    assert res.headers.get("x-data-effects") == "guidelines"
