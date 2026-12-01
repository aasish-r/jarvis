"""Private facts (#543): stored encrypted, read back only by code, never shown."""

import logging
from datetime import date

import pytest
from sqlalchemy import select

from app.domains.finance.capture.unlock_contract import (
    UnlockFactRequest,
    UnlockPasswordRequest,
    WaitingOnFact,
    WaitingOnPassword,
    dump_waiting_on,
    parse_waiting_on,
)
from app.domains.memory import private
from app.domains.memory.models import Memory
from app.domains.memory.schemas import MemoryCreate, MemoryResponse

PAN = "ABCDE1234F"  # a fixture PAN  # pragma: allowlist secret

SENTINELS = ("Asha", PAN, "9876543210", "s3cr3t-pass")


async def test_a_value_round_trips_and_its_row_holds_only_a_label(db, sample_user):
    await private.set_private(db, sample_user.id, "first_name", None, "  Asha ")
    await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-07")
    await private.set_private(
        db,
        sample_user.id,
        "pan",
        None,
        PAN.lower(),
    )
    await private.set_private(db, sample_user.id, "mobile", None, "+91 98765-43210")
    await private.set_private(
        db, sample_user.id, "card_last4", "card-1", "1234", label="HDFC Regalia card"
    )
    await private.set_private(db, sample_user.id, "customer_id", "HDFC Bank", "CUST42")
    await private.set_private(db, sample_user.id, "statement_password", "cas:rta", "s3cr3t-pass")

    facts = await private.private_values(db, sample_user.id)
    assert facts.first_name == "Asha"
    assert facts.date_of_birth == date(1990, 4, 7)
    assert facts.pan == PAN
    assert facts.mobile == "9876543210"
    assert facts.card_last4 == {"card-1": "1234"}
    assert facts.card_last4s == ("1234",)
    assert facts.get("customer_id", "HDFC Bank") == "CUST42"
    assert facts.get("statement_password", "cas:rta") == "s3cr3t-pass"
    assert facts.has("pan") and not facts.has("last_name")

    rows = (await db.execute(select(Memory).where(Memory.category == "private"))).scalars().all()
    labels = {row.text for row in rows}
    assert labels == {
        "First name",
        "Date of birth",
        "PAN",
        "Mobile number",
        "HDFC Regalia card",
        "HDFC Bank customer ID",
        "CAS password (CAMS / KFintech)",
    }
    for row in rows:
        assert all(s.encode() not in row.value_encrypted for s in SENTINELS)


async def test_repr_str_and_format_hide_every_value(db, sample_user, caplog):
    caplog.set_level(logging.DEBUG)
    await private.set_private(db, sample_user.id, "first_name", None, "Asha")
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    await private.set_private(db, sample_user.id, "statement_password", "acc-1", "s3cr3t-pass")
    facts = await private.private_values(db, sample_user.id)
    shown = " ".join([repr(facts), str(facts), f"{facts}", f"{facts!r}", repr([facts])])
    assert "hidden" in shown
    assert not any(s in shown for s in SENTINELS)
    rows = (await db.execute(select(Memory))).scalars().all()
    assert not any(s in repr(rows) for s in SENTINELS)
    assert not any(s in caplog.text for s in SENTINELS)


async def test_state_lists_labels_and_set_flags_without_decrypting(db, sample_user, monkeypatch):
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    await private.set_private(
        db, sample_user.id, "statement_password", "loan-1", "s3cr3t-pass", label="Bajaj loan"
    )

    def boom(_ciphertext):
        raise AssertionError("private_state must not decrypt")

    monkeypatch.setattr(private, "decrypt_secret", boom)
    state = await private.private_state(db, sample_user.id)
    assert [(s.field, s.scope, s.label, s.set) for s in state] == [
        ("pan", None, "PAN", True),
        ("statement_password", "loan-1", "Bajaj loan", True),
    ]
    assert not any(s in repr(state) for s in SENTINELS)


async def test_replacing_forgets_the_previous_row_so_undo_can_restore_it(db, sample_user):
    first = await private.set_private(
        db, sample_user.id, "card_last4", "card-1", "1234", label="SBI Card"
    )
    second = await private.set_private(db, sample_user.id, "card_last4", "card-1", "5678")
    assert first.replaced_id is None
    assert second.replaced_id == first.memory_id
    assert second.label == "SBI Card"  # the label survives a replacement
    old = await db.get(Memory, first.memory_id)
    assert old.status == "forgotten" and old.forgotten_at is not None
    assert (await private.private_values(db, sample_user.id)).card_last4 == {"card-1": "5678"}


async def test_forget_removes_the_fact_from_values_and_state(db, sample_user):
    await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-07")
    assert await private.forget_private(db, sample_user.id, "date_of_birth", None) is True
    assert await private.forget_private(db, sample_user.id, "date_of_birth", None) is False
    assert (await private.private_values(db, sample_user.id)).date_of_birth is None
    assert await private.private_state(db, sample_user.id) == []


async def test_facts_are_per_owner(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    assert (await private.private_values(db, other.id)).pan is None
    assert await private.private_state(db, other.id) == []


async def test_a_value_that_no_longer_decrypts_reads_as_not_set(db, sample_user):
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    row = (await db.execute(select(Memory).where(Memory.category == "private"))).scalar_one()
    row.value_encrypted = b"rotated-key"
    await db.flush()
    assert (await private.private_values(db, sample_user.id)).pan is None


@pytest.mark.parametrize(
    ("field", "scope", "value", "named"),
    [
        ("pan", None, PAN[:-1], "pan"),
        ("date_of_birth", None, "07/04/90", "date_of_birth"),  # a two-digit year
        ("date_of_birth", None, "31/02/1990", "date_of_birth"),
        ("date_of_birth", None, "7 Smarch 1990", "date_of_birth"),
        ("date_of_birth", None, "2999-01-01", "date_of_birth"),
        ("mobile", None, "12345", "mobile"),
        ("card_last4", "card-1", "12a4", "card_last4"),
        ("card_last4", None, "1234", "scope"),
        ("customer_id", None, "CUST42", "scope"),
        ("statement_password", "cas:other", "s3cr3t-pass", "scope"),
        ("pan", "card-1", PAN, "scope"),
        ("first_name", None, "1234", "first_name"),
        ("aadhaar", None, "s3cr3t-pass", "field"),
        ("statement_password", "acc-1", "   ", "statement_password"),
    ],
)
async def test_a_refusal_names_the_field_never_the_value(
    db, sample_user, field, scope, value, named
):
    with pytest.raises(private.InvalidPrivateFact) as refused:
        await private.set_private(db, sample_user.id, field, scope, value)
    assert refused.value.field == named
    assert value.strip() not in str(refused.value) if value.strip() else True
    assert (await db.execute(select(Memory))).scalars().all() == []


@pytest.mark.parametrize(
    "typed",
    [
        "1990-04-07",
        "07/04/1990",
        "7/4/1990",
        "07-04-1990",
        "07.04.1990",
        "07041990",
        " 7 Apr 1990 ",
        "7th April, 1990",
        "07-APR-1990",
        "April 7, 1990",
        "Apr 7 1990",
    ],
)
async def test_a_date_of_birth_is_read_as_people_type_it_day_first(db, sample_user, typed):
    await private.set_private(db, sample_user.id, "date_of_birth", None, typed)
    assert (await private.private_values(db, sample_user.id)).date_of_birth == date(1990, 4, 7)


def test_api_shapes_never_show_a_value():
    fact = UnlockFactRequest(field="pan", value=PAN)
    password = UnlockPasswordRequest(cas_scope="cas:rta", password="s3cr3t-pass")
    assert PAN not in repr(fact) and "s3cr3t-pass" not in repr(password)
    with pytest.raises(ValueError) as refused:
        UnlockPasswordRequest(account_id="a", cas_scope="cas:rta", password="s3cr3t-pass")
    assert "s3cr3t-pass" not in str(refused.value)
    with pytest.raises(ValueError) as refused:
        UnlockFactRequest(field="aadhaar", value="s3cr3t-pass")
    assert "s3cr3t-pass" not in str(refused.value)
    # A plain memory cannot be created as (or turned into) a private one.
    with pytest.raises(ValueError):
        MemoryCreate(text="x", category="private")
    assert "value_encrypted" not in MemoryResponse.model_fields


def test_waiting_on_round_trips_through_its_json_column():
    fact = WaitingOnFact(field="date_of_birth")
    assert parse_waiting_on(dump_waiting_on(fact)) == fact
    password = WaitingOnPassword(
        account_id="card-1",
        tried=[
            {
                "format_id": "f1",
                "label": "first 4 letters of your name + DDMM",
                "source_url": "https://example.com",
                "fields_used": ["first_name", "date_of_birth"],
            }
        ],
    )
    assert parse_waiting_on(dump_waiting_on(password)) == password
    assert parse_waiting_on(None) is None
    assert parse_waiting_on({"need": "guess"}) is None
    with pytest.raises(ValueError):
        WaitingOnPassword()


async def test_a_private_fact_is_never_edited_or_matched_as_a_plain_memory(db, sample_user):
    from app.domains.memory import service

    written = await private.set_private(db, sample_user.id, "pan", None, PAN)
    row = await db.get(Memory, written.memory_id)
    with pytest.raises(ValueError):
        await service.update_memory(db, row, {"category": "other"})
    with pytest.raises(ValueError):
        await service.remember(db, sample_user.id, {"text": "x", "category": "private"})
    plain = await service.remember(db, sample_user.id, {"text": "PAN", "category": "other"})
    assert plain.id != row.id and plain.category == "other"
    assert (await db.get(Memory, row.id)).category == "private"


async def test_undo_of_a_replace_restores_the_old_value(db, sample_user):
    from app.domains.memory import service

    first = await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-07")
    await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-08")
    await service.restore_memory(db, await db.get(Memory, first.memory_id))
    await db.flush()
    facts = await private.private_values(db, sample_user.id)
    assert facts.date_of_birth == date(1990, 4, 7)


async def test_private_facts_stay_out_of_what_the_assistant_loads(db, sample_user):
    from app.domains.memory import service

    await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-07")
    await service.remember(
        db, sample_user.id, {"text": "Maid comes Tuesdays", "domain": "everywhere"}
    )
    rows = await service.everywhere_memories(db, sample_user.id)
    assert [row.text for row in rows] == ["Maid comes Tuesdays"]
    assert await service.domain_memories(db, sample_user.id, "looked_up") == []
    assert await service.search_memories(db, sample_user.id, "birth") == []


async def test_a_blank_scope_is_refused_for_a_scoped_fact(db, sample_user):
    with pytest.raises(private.InvalidPrivateFact):
        await private.set_private(db, sample_user.id, "customer_id", "   ", "CUST42")
