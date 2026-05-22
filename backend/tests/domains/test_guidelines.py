"""End-to-end tests for the guidelines domain (Phase 7).

Each test maps to a CONTEXT decision (D-03..D-09) plus the universal cross-user
isolation pattern. Validation failures (Pydantic ``Literal`` and validators) return
422 per ``test_goal_status.py:67`` precedent; successful POST returns 200 per the
``goals`` analog.
"""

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


# ---- D-03: time_budget shape ----


async def test_create_time_budget(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
            "dow_mask": "MTWTF--",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["kind"] == "time_budget"
    assert body["is_hard"] is False  # D-07 default soft
    assert body["dow_mask"] == "MTWTF--"
    assert body["status"] == "active"
    assert body["params"]["category"] == "deep_work"


# ---- D-04: rule per-type validators (3 branches) ----


async def test_create_rule_no_meetings_before_requires_end_time(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "rule",
            "params": {"kind": "rule", "type": "no_meetings_before"},
        },
    )
    assert res.status_code == 422
    assert "no_meetings_before requires end_time" in res.text


async def test_create_rule_no_meetings_after_requires_start_time(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "rule",
            "params": {"kind": "rule", "type": "no_meetings_after"},
        },
    )
    assert res.status_code == 422
    assert "no_meetings_after requires start_time" in res.text


async def test_create_rule_protect_block_requires_both_times(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "rule",
            "params": {
                "kind": "rule",
                "type": "protect_block",
                "start_time": "09:00",
            },
        },
    )
    assert res.status_code == 422


async def test_create_rule_protect_block_end_after_start(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "rule",
            "params": {
                "kind": "rule",
                "type": "protect_block",
                "start_time": "11:00",
                "end_time": "09:00",
            },
        },
    )
    assert res.status_code == 422


# ---- D-06: category Literal enforcement ----


async def test_invalid_category_rejected(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "focus",  # not in EFFORT_CATEGORIES
                "target_minutes": 240,
                "period": "daily",
            },
        },
    )
    assert res.status_code == 422


# ---- D-05: dow_mask default + validation ----


async def test_dow_mask_default_is_every_day(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 60,
                "period": "daily",
            },
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["dow_mask"] == "MTWTFSS"


async def test_invalid_dow_mask_rejected(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 60,
                "period": "daily",
            },
            "dow_mask": "MWXTF--",  # 'X' invalid at idx 2 (canonical 'W')
        },
    )
    assert res.status_code == 422


# ---- D-07/D-08: is_hard default + PATCH toggle ----


async def test_patch_is_hard_toggle(client, auth_and_user):
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "rule",
            "params": {
                "kind": "rule",
                "type": "protect_block",
                "start_time": "09:00",
                "end_time": "11:00",
            },
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]
    assert created.json()["is_hard"] is False

    patched = await client.patch(
        f"/api/guidelines/{g_id}",
        headers=headers,
        json={"is_hard": True},
    )
    assert patched.status_code == 200
    assert patched.json()["is_hard"] is True


# ---- CR-02: PATCH kind/params alignment guards ----


async def test_patch_kind_without_params_rejected(client, auth_and_user):
    """PATCH that flips top-level kind without supplying matching params is rejected.

    Without this guard, top-level kind would shift while params stayed shaped
    for the old kind — silent data corruption (REVIEW.md CR-02).
    """
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 60,
                "period": "daily",
            },
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    patched = await client.patch(
        f"/api/guidelines/{g_id}",
        headers=headers,
        json={"kind": "rule"},
    )
    assert patched.status_code == 422, patched.text
    assert "kind" in patched.text.lower()


async def test_patch_params_only_with_mismatched_kind_rejected(client, auth_and_user):
    """PATCH that supplies only `params` whose kind differs from the row is rejected.

    The schema validator only sees fields on the request; the router re-validates
    params.kind against the persisted row's kind. (REVIEW.md CR-02 second branch.)
    """
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 60,
                "period": "daily",
            },
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    patched = await client.patch(
        f"/api/guidelines/{g_id}",
        headers=headers,
        json={
            "params": {
                "kind": "rule",
                "type": "protect_block",
                "start_time": "09:00",
                "end_time": "11:00",
            },
        },
    )
    assert patched.status_code == 422, patched.text
    assert "kind" in patched.text.lower()


async def test_patch_kind_with_matching_params_accepted(client, auth_and_user):
    """PATCH that supplies BOTH kind and matching params is accepted (positive control)."""
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 60,
                "period": "daily",
            },
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    patched = await client.patch(
        f"/api/guidelines/{g_id}",
        headers=headers,
        json={
            "kind": "rule",
            "params": {
                "kind": "rule",
                "type": "protect_block",
                "start_time": "09:00",
                "end_time": "11:00",
            },
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["kind"] == "rule"
    assert patched.json()["params"]["kind"] == "rule"


# ---- D-09: DELETE archives (soft delete) ----


async def test_delete_archives_not_hard_deletes(client, auth_and_user):
    headers, _ = auth_and_user
    created = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    deleted = await client.delete(f"/api/guidelines/{g_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True}

    active = await client.get("/api/guidelines?status=active", headers=headers)
    assert active.status_code == 200
    assert all(g["id"] != g_id for g in active.json())

    archived = await client.get("/api/guidelines?status=archived", headers=headers)
    assert archived.status_code == 200
    assert any(g["id"] == g_id for g in archived.json())


# ---- Universal: cross-user isolation ----


async def test_user_scoping(client, auth_and_user):
    headers_a, _user_a_id = auth_and_user

    # User A creates a guideline.
    created = await client.post(
        "/api/guidelines",
        headers=headers_a,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
        },
    )
    assert created.status_code == 200, created.text
    g_id = created.json()["id"]

    # Register a second user (distinct email — fixture's email is taken).
    res_b = await client.post(
        "/api/auth/register",
        json={
            "email": "guideline_b@example.com",
            "password": _TEST_PASSWORD,
            "name": "B",
        },
    )
    assert res_b.status_code == 200, res_b.text
    headers_b = {"Authorization": f"Bearer {res_b.json()['token']}"}

    # User B sees an empty list.
    list_b = await client.get("/api/guidelines", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json() == []

    # User B cannot fetch User A's guideline by id.
    get_b = await client.get(f"/api/guidelines/{g_id}", headers=headers_b)
    assert get_b.status_code == 404
