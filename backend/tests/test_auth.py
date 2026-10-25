import re
import time
from email import message_from_string
from pathlib import Path

import jwt
import pytest

from app.config import settings
from app.core.auth.service import decode_token

FORGOT_PASSWORD_DETAIL = "If that email is registered, a temporary password is on its way."
TEMPORARY_PASSWORD_SUBJECT = "Your Jarvis temporary password"
TEMPORARY_PASSWORD_RE = re.compile(r"temporary password is:\s*(\S+)", re.IGNORECASE)
TEMP_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _register_payload(
    email: str = "test@example.com", password: str = "secret123", name: str = "Test User"
) -> dict[str, str]:
    return {"email": email, "password": password, "name": name}


@pytest.fixture
def outbox(tmp_path, monkeypatch):
    """Capture outbound email as .eml files instead of talking SMTP."""
    monkeypatch.setattr(settings, "email_outbox_dir", str(tmp_path))
    monkeypatch.setattr(settings, "smtp_host", "")
    return tmp_path


def _emails(outbox: Path) -> list[Path]:
    return sorted(outbox.glob("*.eml"))


def _message(outbox: Path, index: int = -1):
    emails = _emails(outbox)
    assert emails, "expected an email in the outbox"
    return message_from_string(emails[index].read_text(encoding="utf-8"))


def _body(outbox: Path, index: int = -1) -> str:
    payload = _message(outbox, index).get_payload(decode=True)
    assert isinstance(payload, bytes)
    return payload.decode()


def _temp_password(outbox: Path) -> str:
    match = TEMPORARY_PASSWORD_RE.search(_body(outbox))
    assert match is not None, "temporary password not found in email body"
    return match.group(1)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _issue_temp_password(
    client, outbox: Path, *, email: str = "test@example.com", password: str = "secret123"
) -> str:
    await client.post("/api/auth/register", json=_register_payload(email=email, password=password))
    response = await client.post("/api/auth/forgot-password", json={"email": email})
    assert response.status_code == 200
    return _temp_password(outbox)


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
    assert data["user"]["must_change_password"] is False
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
    response = await client.get("/api/auth/me", headers=_auth(token))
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
        headers=_auth(token),
        json={"name": "Updated Name", "preferences": {"push_level": 4}},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Updated Name"
    assert response.json()["preferences"]["push_level"] == 4


async def test_forgot_password_unknown_email_is_opaque(client, outbox):
    response = await client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert response.status_code == 200
    assert response.json() == {"detail": FORGOT_PASSWORD_DETAIL}
    assert _emails(outbox) == []


async def test_forgot_password_emails_temporary_password(client, outbox):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post("/api/auth/forgot-password", json={"email": "test@example.com"})
    assert response.status_code == 200
    assert response.json() == {"detail": FORGOT_PASSWORD_DETAIL}

    emails = _emails(outbox)
    assert len(emails) == 1
    message = _message(outbox)
    assert message["Subject"] == TEMPORARY_PASSWORD_SUBJECT
    assert message["To"] == "test@example.com"
    body = _body(outbox)
    assert "Hi Test User," in body
    assert "pick a new password" in body
    # A reset already replaced the password; "ignore this email" would lock the
    # user out if they did not request it.
    assert "someone may have tried to reset your password" in body

    temp_password = _temp_password(outbox)
    assert len(temp_password) == 16
    assert set(temp_password) <= set(TEMP_PASSWORD_ALPHABET)

    # The temporary password replaced the old one.
    old_login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": "secret123"}
    )
    assert old_login.status_code == 401
    temp_login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": temp_password}
    )
    assert temp_login.status_code == 200
    assert temp_login.json()["user"]["must_change_password"] is True


async def test_temp_login_issues_scoped_token(client, outbox):
    temp_password = await _issue_temp_password(client, outbox)
    temp_login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": temp_password}
    )
    token = temp_login.json()["token"]
    assert decode_token(token)["scope"] == "password_change"

    # /me is the exception the forced-change screen needs.
    me = await client.get("/api/auth/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["must_change_password"] is True

    # Every other route rejects the scoped token with 403 (never 401: the SPA
    # would log the user out instead of showing the change-password screen).
    for path in ("/api/goals", "/api/tasks"):
        blocked = await client.get(path, headers=_auth(token))
        assert blocked.status_code == 403, path
        assert blocked.json() == {"detail": "Password change required"}


async def test_change_password_with_temp_token_restores_full_access(client, outbox):
    temp_password = await _issue_temp_password(client, outbox)
    temp_login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": temp_password}
    )
    temp_token = temp_login.json()["token"]

    response = await client.post(
        "/api/auth/change-password",
        headers=_auth(temp_token),
        json={
            "current_password": temp_password,
            "new_password": "newsecret123",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["must_change_password"] is False
    token = data["token"]
    assert decode_token(token)["scope"] is None

    # The returned token is a full token, not a change-scoped one.
    goals = await client.get("/api/goals", headers=_auth(token))
    assert goals.status_code == 200

    # The new password works for a normal login; the temporary one is gone.
    login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": "newsecret123"}
    )
    assert login.status_code == 200
    assert login.json()["user"]["must_change_password"] is False
    temp_login_again = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": temp_password}
    )
    assert temp_login_again.status_code == 401


async def test_change_password_with_normal_token(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    token = reg.json()["token"]

    wrong = await client.post(
        "/api/auth/change-password",
        headers=_auth(token),
        json={
            "current_password": "notmypassword",
            "new_password": "newsecret123",
        },
    )
    assert wrong.status_code == 400

    response = await client.post(
        "/api/auth/change-password",
        headers=_auth(token),
        json={"current_password": "secret123", "new_password": "newsecret123"},
    )
    assert response.status_code == 200
    assert response.json()["user"]["must_change_password"] is False
    goals = await client.get("/api/goals", headers=_auth(response.json()["token"]))
    assert goals.status_code == 200


async def test_change_password_rejects_short_new_password(client, outbox):
    temp_password = await _issue_temp_password(client, outbox)
    temp_login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": temp_password}
    )
    response = await client.post(
        "/api/auth/change-password",
        headers=_auth(temp_login.json()["token"]),
        json={
            "current_password": temp_password,
            "new_password": "short",
        },
    )
    assert response.status_code == 422


async def test_forgot_password_cooldown_suppresses_second_email(client, outbox, monkeypatch):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    await client.post("/api/auth/forgot-password", json={"email": "test@example.com"})
    assert len(_emails(outbox)) == 1

    # Still 200, still opaque — but the cooldown means no second mail.
    second = await client.post("/api/auth/forgot-password", json={"email": "test@example.com"})
    assert second.status_code == 200
    assert second.json() == {"detail": FORGOT_PASSWORD_DETAIL}
    assert len(_emails(outbox)) == 1

    # Once the cooldown elapses a new temporary password goes out.
    monkeypatch.setattr(settings, "password_reset_cooldown_seconds", 0)
    third = await client.post("/api/auth/forgot-password", json={"email": "test@example.com"})
    assert third.status_code == 200
    assert len(_emails(outbox)) == 2


async def test_normal_login_unaffected(client, outbox):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": "secret123"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["must_change_password"] is False
    token = data["token"]
    assert decode_token(token)["scope"] is None
    goals = await client.get("/api/goals", headers=_auth(token))
    assert goals.status_code == 200


async def test_scoped_token_survives_naive_db_datetime(client, db, outbox):
    """SQLite returns password_changed_at without tzinfo; the token check must still pass."""
    from sqlalchemy import select

    from app.core.models import User

    temp_password = await _issue_temp_password(client, outbox)
    login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": temp_password}
    )
    token = login.json()["token"]

    user = (await db.execute(select(User).where(User.email == "test@example.com"))).scalar_one()
    # What a fresh session reads back from SQLite: naive UTC wall time. Before
    # the naive-as-UTC normalization the comparison below would read it as local
    # time and reject the (perfectly valid) change-scoped token on a non-UTC host.
    user.password_changed_at = user.password_changed_at.replace(tzinfo=None)
    await db.flush()

    me = await client.get("/api/auth/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["must_change_password"] is True


async def test_forgot_password_without_email_delivery_keeps_password(client, monkeypatch):
    # No SMTP and no outbox: delivering is impossible, so the reset must not
    # replace the password (that would lock the account out with no recovery).
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "email_outbox_dir", "")
    reg = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    assert reg.status_code == 200

    response = await client.post("/api/auth/forgot-password", json={"email": "test@example.com"})
    assert response.status_code == 200
    assert response.json() == {"detail": FORGOT_PASSWORD_DETAIL}

    login = await client.post(
        "/api/auth/login", json={"email": "test@example.com", "password": "secret123"}
    )
    assert login.status_code == 200
    assert login.json()["user"]["must_change_password"] is False


async def test_reset_invalidates_tokens_issued_before(client, outbox):
    """A reset bumps password_changed_at, so pre-reset JWTs stop working."""
    reg = await client.post("/api/auth/register", json=_register_payload())
    user_id = decode_token(reg.json()["token"])["sub"]
    # Backdate iat instead of sleeping a second: the dependency compares whole
    # seconds, so a token minted in the same second as the reset would survive.
    stale = jwt.encode(
        {"sub": user_id, "iat": int(time.time()) - 60, "exp": int(time.time()) + 3600},
        settings.jwt_secret,
        algorithm="HS256",
    )
    assert (await client.get("/api/goals", headers=_auth(stale))).status_code == 200

    reset = await client.post("/api/auth/forgot-password", json={"email": "test@example.com"})
    assert reset.status_code == 200
    assert (await client.get("/api/goals", headers=_auth(stale))).status_code == 401
