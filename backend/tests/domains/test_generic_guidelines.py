import pytest

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "generic_guideline@example.com",
            "password": _TEST_PASSWORD,
            "name": "Test User",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


# ---- API Tests ----


@pytest.mark.asyncio
async def test_create_generic_guideline_api(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "Do not schedule deep work after 6 PM",
            "is_hard": True,
            "dow_mask": "MTWTF--",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["kind"] == "generic"
    assert body["is_hard"] is True
    assert body["dow_mask"] == "MTWTF--"
    assert body["status"] == "active"
    assert body["params"]["text"] == "Do not schedule deep work after 6 PM"
