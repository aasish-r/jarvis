"""The owner sees one private fact's value on tap (#547, ADR-0058 addendum).

``POST /api/memories/{id}/reveal`` answers only the owner's own active private row,
with ``Cache-Control: no-store``; every other id gets the same 404 as a missing
memory. The list still carries no value, the Assistant's per-turn block points to
Show in Settings › Memory and never carries one, and no log line carries one.
"""

import json
import logging

from app.core.auth.service import create_token
from app.core.models import User
from app.domains.memory import private, service

PAN = "QWERT6789Z"  # a fixture PAN  # pragma: allowlist secret
MOBILE = "9123456780"
NAME = "Zorabel"
PASSWORD = "pw-Sentinel-55"  # pragma: allowlist secret
SENTINELS = (PAN, MOBILE, NAME, PASSWORD, "1987-03-09")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _other_user(db) -> User:
    user = User(email="other@e.com", password_hash="x", name="O")
    db.add(user)
    await db.flush()
    return user


def _reveal(client, user_id: str, memory_id: str):
    return client.post(f"/api/memories/{memory_id}/reveal", headers=_headers(user_id))


async def test_the_owner_sees_each_value_as_stored_and_never_cached(
    client, db, sample_user, caplog
):
    caplog.set_level(logging.DEBUG)
    pan = await private.set_private(db, sample_user.id, "pan", None, PAN.lower())
    dob = await private.set_private(db, sample_user.id, "date_of_birth", None, "09/03/1987")
    mobile = await private.set_private(db, sample_user.id, "mobile", None, f"+91 {MOBILE}")
    name = await private.set_private(db, sample_user.id, "first_name", None, f"  {NAME} ")
    password = await private.set_private(
        db, sample_user.id, "statement_password", "cas:rta", PASSWORD
    )

    expected = {
        pan.memory_id: PAN,
        dob.memory_id: "1987-03-09",
        mobile.memory_id: MOBILE,
        name.memory_id: NAME,
        password.memory_id: PASSWORD,
    }
    for memory_id, value in expected.items():
        response = await _reveal(client, sample_user.id, memory_id)
        assert response.status_code == 200
        assert response.json() == {"value": value}  # exactly one value, nothing else
        assert response.headers["cache-control"] == "no-store"

    assert not any(s in caplog.text for s in SENTINELS)
    assert "Private fact revealed" in caplog.text and "field=pan" in caplog.text


async def test_every_other_row_answers_the_same_404_as_a_missing_memory(client, db, sample_user):
    other = await _other_user(db)
    theirs = await private.set_private(db, other.id, "pan", None, PAN)
    forgotten = await private.set_private(db, sample_user.id, "mobile", None, MOBILE)
    await private.forget_private(db, sample_user.id, "mobile", None)
    plain = await service.remember(db, sample_user.id, {"text": "Likes filter coffee"})

    missing = await client.get("/api/memories/no-such-id", headers=_headers(sample_user.id))
    assert missing.status_code == 404

    for memory_id in (theirs.memory_id, forgotten.memory_id, plain.id, "no-such-id"):
        response = await _reveal(client, sample_user.id, memory_id)
        assert response.status_code == 404
        assert response.json() == missing.json()
        assert not any(s in response.text for s in SENTINELS)

    # The owner still sees their own.
    assert (await _reveal(client, other.id, theirs.memory_id)).json() == {"value": PAN}


async def test_a_value_that_no_longer_decrypts_reads_as_not_set(
    client, db, sample_user, monkeypatch
):
    written = await private.set_private(db, sample_user.id, "pan", None, PAN)

    def _rotated(_token):
        raise ValueError("bad token")

    monkeypatch.setattr(private, "decrypt_secret", _rotated)
    response = await _reveal(client, sample_user.id, written.memory_id)
    assert response.status_code == 404
    assert response.json() == {"detail": "Memory not found"}


async def test_reveal_needs_a_signed_in_user(client, db, sample_user):
    written = await private.set_private(db, sample_user.id, "pan", None, PAN)
    response = await client.post(f"/api/memories/{written.memory_id}/reveal")
    assert response.status_code in (401, 403)
    assert PAN not in response.text


async def test_the_list_still_carries_no_value(client, db, sample_user):
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    await private.set_private(db, sample_user.id, "statement_password", "acc-1", PASSWORD)
    for status in ("active", "all"):
        listed = await client.get(
            f"/api/memories?status={status}", headers=_headers(sample_user.id)
        )
        assert listed.status_code == 200
        assert {m["private"]["field"] for m in listed.json()["memories"]} == {
            "pan",
            "statement_password",
        }
        assert not any(s in listed.text for s in SENTINELS)


async def test_the_assistant_points_to_show_and_never_carries_a_value(db, sample_user):
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    await private.set_private(db, sample_user.id, "mobile", None, MOBILE)
    block = await service.private_context_block(db, sample_user.id)

    assert "cannot read it" in block
    assert "tap Show on that row in Settings › Memory (What Jarvis knows)" in block
    assert "never guess or repeat a value" in block
    assert "- PAN: known" in block and "- Mobile number: known" in block
    assert not any(s in json.dumps(block) or s in block for s in SENTINELS)


def test_no_capability_reaches_reveal():
    from app.ai.capabilities import build_default_registry

    registry = build_default_registry()
    for capability in registry.all():
        source = json.dumps(capability.input_schema.model_json_schema())
        assert "reveal" not in capability.name and "reveal" not in source
