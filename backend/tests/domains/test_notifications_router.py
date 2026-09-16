from __future__ import annotations

import itertools

import pytest

_emails = itertools.count()


async def _auth_headers(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": f"n{next(_emails)}@e.com",
            "password": "secret123",  # noqa: S105  # pragma: allowlist secret
            "name": "N",
        },
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.mark.asyncio
async def test_enroll_then_list_channels(client):
    headers = await _auth_headers(client)
    response = await client.post(
        "/api/notifications/enroll",
        headers=headers,
        json={"kind": "web_push", "token": '{"endpoint":"https://x"}', "platform": "chrome-mac"},
    )
    assert response.status_code == 200, response.text
    channel_id = response.json()["id"]

    listed = await client.get("/api/notifications/channels", headers=headers)
    assert [channel["id"] for channel in listed.json()] == [channel_id]


@pytest.mark.asyncio
async def test_device_token_can_enroll_its_fcm_channel(client, db):
    import bcrypt

    from app.core.models import User
    from app.domains.wellbeing.models import WellbeingDevice

    user = User(email="device-notifications@example.com", password_hash="x", name="Device")
    db.add(user)
    await db.flush()
    secret = "device-enroll-secret"  # pragma: allowlist secret
    device = WellbeingDevice(
        user_id=user.id,
        name="Phone",
        token_hash=bcrypt.hashpw(secret.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()

    response = await client.post(
        "/api/notifications/device/enroll",
        headers={"Authorization": f"Bearer {device.id}.{secret}"},
        json={"kind": "fcm", "token": "fcm-token", "platform": "android"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["kind"] == "fcm"


@pytest.mark.asyncio
async def test_delete_channel(client):
    headers = await _auth_headers(client)
    channel_id = (
        await client.post(
            "/api/notifications/enroll",
            headers=headers,
            json={"kind": "fcm", "token": "tok-1"},
        )
    ).json()["id"]

    deleted = await client.delete(f"/api/notifications/channels/{channel_id}", headers=headers)
    assert deleted.status_code == 200


@pytest.mark.asyncio
async def test_enroll_channel_declares_notifications_effect(client):
    headers = await _auth_headers(client)
    response = await client.post(
        "/api/notifications/enroll",
        headers=headers,
        json={"kind": "fcm", "token": "tok-effect", "platform": "android"},
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("x-data-effects") == "notifications"


@pytest.mark.asyncio
async def test_vapid_public_key(client):
    headers = await _auth_headers(client)
    response = await client.get("/api/notifications/vapid-public-key", headers=headers)
    assert response.status_code == 200
    assert "public_key" in response.json()


@pytest.mark.asyncio
async def test_enroll_rejects_empty_token(client):
    headers = await _auth_headers(client)
    response = await client.post(
        "/api/notifications/enroll",
        headers=headers,
        json={"kind": "web_push", "token": ""},
    )
    assert response.status_code == 422
