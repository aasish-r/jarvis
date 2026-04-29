import pytest

from app.domains.audit.models import AiAuditLog


@pytest.fixture
async def auth_and_user(client, db):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    token = res.json()["token"]
    user_id = res.json()["user"]["id"]
    return {"Authorization": f"Bearer {token}"}, user_id


async def test_list_audit_empty(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.get("/api/audit", headers=headers)
    assert res.status_code == 200
    assert res.json() == []


async def test_list_audit_with_entries(client, auth_and_user, db):
    headers, user_id = auth_and_user
    db.add(
        AiAuditLog(
            user_id=user_id,
            action_type="extraction",
            input_summary="Journal entry",
            output_data={"tasks": []},
            model_used="deepseek/deepseek-chat",
        )
    )
    db.add(
        AiAuditLog(
            user_id=user_id,
            action_type="planning",
            input_summary="Weekly plan",
            output_data={},
            model_used="deepseek/deepseek-chat",
        )
    )
    await db.flush()
    res = await client.get("/api/audit", headers=headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


async def test_filter_by_action_type(client, auth_and_user, db):
    headers, user_id = auth_and_user
    db.add(
        AiAuditLog(
            user_id=user_id,
            action_type="extraction",
            input_summary="E1",
            output_data={},
            model_used="m",
        )
    )
    db.add(
        AiAuditLog(
            user_id=user_id,
            action_type="planning",
            input_summary="P1",
            output_data={},
            model_used="m",
        )
    )
    await db.flush()
    res = await client.get("/api/audit?action_type=extraction", headers=headers)
    assert len(res.json()) == 1
    assert res.json()[0]["action_type"] == "extraction"


async def test_get_single_audit_log(client, auth_and_user, db):
    headers, user_id = auth_and_user
    log = AiAuditLog(
        user_id=user_id,
        action_type="extraction",
        input_summary="Test",
        output_data={"test": "data"},
        model_used="m",
    )
    db.add(log)
    await db.flush()
    res = await client.get(f"/api/audit/{log.id}", headers=headers)
    assert res.status_code == 200
    assert res.json()["action_type"] == "extraction"


async def test_audit_user_scoped(client, db):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    u1_id = r1.json()["user"]["id"]
    u2_id = r2.json()["user"]["id"]
    db.add(
        AiAuditLog(
            user_id=u1_id,
            action_type="extraction",
            input_summary="U1",
            output_data={},
            model_used="m",
        )
    )
    db.add(
        AiAuditLog(
            user_id=u2_id,
            action_type="extraction",
            input_summary="U2",
            output_data={},
            model_used="m",
        )
    )
    await db.flush()
    assert len((await client.get("/api/audit", headers=h1)).json()) == 1
    assert len((await client.get("/api/audit", headers=h2)).json()) == 1
