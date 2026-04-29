async def test_register(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["user"]["email"] == "test@example.com"
    assert data["user"]["name"] == "Test User"
    assert "password_hash" not in data["user"]


async def test_register_duplicate_email(client):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "other", "name": "Other User"},
    )
    assert response.status_code == 400


async def test_login(client):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "secret123"},
    )
    assert response.status_code == 200
    assert "token" in response.json()


async def test_login_wrong_password(client):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "wrong"},
    )
    assert response.status_code == 401


async def test_me(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    token = reg.json()["token"]
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "test@example.com"


async def test_me_no_token(client):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401


async def test_update_profile(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    token = reg.json()["token"]
    response = await client.patch(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Updated Name", "preferences": {"push_level": 4}},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Updated Name"
    assert response.json()["preferences"]["push_level"] == 4
