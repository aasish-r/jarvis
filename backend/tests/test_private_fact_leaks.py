"""No private-fact value leaks from any memory or Conversation surface (#543 T3).

Seeds sentinel values, then reads every surface that could carry one: the memory
API, the Conversation API, the stored messages, the stored action params, the
audit rows, the model's later-turn history and system prompt, the memory.list
capability, and every captured log line. AC10, AC11.
"""

import json
import logging
import re

import pytest
from sqlalchemy import select

from app.ai.assistant import get_assistant_llm, stream_turn
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.domains.assistant_actions.models import AssistantAction
from app.domains.audit.models import AiAuditLog
from app.domains.conversation.models import Message
from app.domains.memory import private
from app.domains.memory.service import PRIVATE_MASK

PAN = "QWERT6789Z"  # a fixture PAN  # pragma: allowlist secret
MOBILE = "9123456780"
NAME = "Zorabel"
CARD = "4821"
CUSTOMER = "CUST7731"
PASSWORD = "pw-Sentinel-55"  # pragma: allowlist secret

# Any spelling of a value a person or the model might produce.
LEAK_PATTERNS = [
    re.compile(r"q\W*w\W*e\W*r\W*t\W*6\W*7\W*8\W*9\W*z", re.IGNORECASE),
    re.compile(r"9\W*1\W*2\W*3\W*4\W*5\W*6\W*7\W*8\W*0"),
    re.compile(r"zorabel", re.IGNORECASE),
    re.compile(r"1987"),  # the date-of-birth year
    re.compile(r"(?<!\d)4821(?!\d)"),
    re.compile(r"cust7731", re.IGNORECASE),
    re.compile(r"sentinel-55", re.IGNORECASE),
]


# Record ids are random UUIDs and can contain a short sentinel ("…1987…") by chance.
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)


def _leaks(text: str) -> list[str]:
    text = UUID.sub("<id>", text)
    return [pattern.pattern for pattern in LEAK_PATTERNS if pattern.search(text)]


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


class _ChattyLLM:
    """Turn 1 saves three private facts, then (misbehaving) echoes one in its reply.

    Turn 2 answers in prose; every step records what the model was sent.
    """

    def __init__(self):
        self.calls = 0
        self.sent: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        self.sent.append(
            json.dumps({"system": system_prompt, "messages": messages}, ensure_ascii=False)
        )
        if self.calls == 1:
            for index, (field, value) in enumerate(
                (("pan", PAN), ("date_of_birth", "1987-11-03"), ("first_name", NAME))
            ):
                yield ChatChunk(
                    tool_call=ToolCall(
                        id=f"call_{index}",
                        name="memory__remember",
                        arguments={"text": value, "private": field},
                    )
                )
        elif self.calls == 2:
            yield ChatChunk(text=f"Saved privately, {NAME}: your PAN {PAN} is safe.")
        else:
            yield ChatChunk(text="I know your PAN and date of birth.")


async def _seed_other_facts(db, user_id: str) -> None:
    await private.set_private(db, user_id, "mobile", None, f"+91 {MOBILE[:5]} {MOBILE[5:]}")
    await private.set_private(db, user_id, "card_last4", "card-1", CARD, label="Axis Ace card")
    await private.set_private(db, user_id, "customer_id", "Axis Bank", CUSTOMER)
    await private.set_private(db, user_id, "statement_password", "cas:depository", PASSWORD)
    await db.flush()


@pytest.mark.asyncio
async def test_no_surface_carries_a_private_value(client, db, sample_user, caplog):
    from app.main import app

    caplog.set_level(logging.DEBUG)
    await _seed_other_facts(db, sample_user.id)
    llm = _ChattyLLM()
    app.dependency_overrides[get_assistant_llm] = lambda: llm
    headers = _headers(sample_user.id)
    said = (
        f"my pan is {PAN[:5].lower()} {PAN[5:].lower()}, I'm {NAME} and I was born on "
        "3rd November 1987"
    )

    first = await client.post("/api/conversation/turn", headers=headers, json={"message": said})
    second = await client.post(
        "/api/conversation/turn", headers=headers, json={"message": "what do you know?"}
    )

    assert first.status_code == 200 and second.status_code == 200
    # The facts were saved (code can read them back).
    facts = await private.private_values(db, sample_user.id)
    assert facts.pan == PAN and facts.first_name == NAME and facts.date_of_birth.year == 1987

    # Stored messages: the user's words and the echoing reply are masked.
    messages = (
        (await db.execute(select(Message).order_by(Message.created_at, Message.id))).scalars().all()
    )
    assert [m.role for m in messages] == ["user", "assistant", "user", "assistant"]
    assert PRIVATE_MASK in messages[0].content
    assert messages[0].content.startswith("my pan is")
    for message in messages:
        assert _leaks(message.content) == [], message.content

    # The model's later turn sees only that the facts are known.
    later = llm.sent[-1]
    assert _leaks(later) == []
    assert "PAN: known" in later and "Date of birth: known" in later
    assert "Card's last 4 digits for Axis Ace card: known" in later

    # Stored tool-call params and audit rows carry the mask.
    actions = (await db.execute(select(AssistantAction))).scalars().all()
    audits = (await db.execute(select(AiAuditLog))).scalars().all()
    assert len(actions) == 3 and audits
    for row in actions:
        assert row.params["text"] == PRIVATE_MASK
        assert _leaks(json.dumps(row.params)) == []
    for row in audits:
        assert _leaks(row.input_summary) == []
        assert _leaks(json.dumps(row.output_data)) == []

    # Every read API.
    reads = [
        await client.get("/api/conversation", headers=headers),
        await client.get("/api/memories?status=all", headers=headers),
    ]
    listed = reads[1].json()["memories"]
    assert {row["private"]["field"] for row in listed} >= {"pan", "mobile", "statement_password"}
    reads.extend(
        [await client.get(f"/api/memories/{row['id']}", headers=headers) for row in listed]
    )
    for response in reads:
        assert response.status_code == 200
        assert _leaks(response.text) == [], response.request.url

    # Nothing logged a value.
    assert _leaks(caplog.text) == []


@pytest.mark.asyncio
async def test_the_within_turn_history_is_masked_after_the_save(db, sample_user):
    """After the save, the next model step in the same turn already sees the mask."""
    llm = _ChattyLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, f"pan {PAN}, name {NAME}", llm)]

    step_two = llm.sent[1]
    assert _leaks(step_two) == []
    assert PRIVATE_MASK in step_two


@pytest.mark.asyncio
async def test_memory_reads_and_put_never_echo_a_value(client, db, sample_user, caplog):
    from app.ai.capabilities import build_default_registry
    from app.ai.capabilities.contract import CapabilityContext
    from app.domains.memory.service import memory_digest_rows, private_context_block

    caplog.set_level(logging.DEBUG)
    headers = _headers(sample_user.id)
    await _seed_other_facts(db, sample_user.id)

    put = await client.put(
        "/api/memories/private", headers=headers, json={"field": "pan", "value": PAN}
    )
    replaced = await client.put(
        "/api/memories/private", headers=headers, json={"field": "pan", "value": PAN.lower()}
    )
    bad = await client.put(
        "/api/memories/private",
        headers=headers,
        json={"field": "mobile", "value": f"{MOBILE}{NAME}"},
    )

    assert put.status_code == 200 and replaced.status_code == 200 and bad.status_code == 400
    for response in (put, replaced, bad):
        assert _leaks(response.text) == []

    from datetime import UTC, date, datetime

    capability = build_default_registry().get("memory.list")
    context = CapabilityContext(db=db, user_id=sample_user.id, today=date.today())
    listed = await capability.run(context, capability.input_schema.model_validate({}))
    rows = await memory_digest_rows(db, sample_user.id, datetime.now(UTC))
    block = await private_context_block(db, sample_user.id)
    facts = await private.private_values(db, sample_user.id)

    assert _leaks(json.dumps(listed.output)) == []
    assert _leaks(json.dumps([view.params for view in listed.views])) == []
    assert _leaks(json.dumps(rows)) == []
    assert _leaks(block) == [] and "PAN: known" in block
    assert _leaks(repr(facts)) == [] and _leaks(f"{facts}") == []
    assert _leaks(caplog.text) == []


class _SavesLastNameAndDob:
    """Step 1 saves a last name and a date of birth; step 2 replies in prose."""

    def __init__(self):
        self.calls = 0
        self.sent: list[list[dict]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        self.sent.append(json.loads(json.dumps(messages)))
        if self.calls == 1:
            for index, (field, value) in enumerate(
                (("last_name", "Will"), ("date_of_birth", "1990-04-07"))
            ):
                yield ChatChunk(
                    tool_call=ToolCall(
                        id=f"call_{index}",
                        name="memory__remember",
                        arguments={"text": value, "private": field},
                    )
                )
        else:
            yield ChatChunk(text="Saved privately. I will remember the ₹7490 bill too.")


@pytest.mark.asyncio
async def test_masking_reaches_only_the_current_turn_and_matches_exactly(db, sample_user):
    """W1fix item 2: earlier turns are never rewritten; "will" and "₹7490" are not values."""
    from app.domains.conversation.service import append_message, get_or_create_active

    conversation = await get_or_create_active(db, sample_user.id)
    earlier_user = "I will pay the ₹7490 bill on 07/04 and the 1990s were fun"
    earlier_reply = "Okay, I will remind you about ₹7490."
    await append_message(db, conversation.id, "user", earlier_user)
    await append_message(db, conversation.id, "assistant", earlier_reply)
    await db.flush()
    llm = _SavesLastNameAndDob()
    said = "my last name is Will and I was born on 07/04/1990, will you keep it? ₹7490 is rent"

    events = [event async for event in stream_turn(db, sample_user.id, said, llm)]

    messages = (
        (await db.execute(select(Message).order_by(Message.created_at, Message.id))).scalars().all()
    )
    assert [m.content for m in messages[:2]] == [earlier_user, earlier_reply]
    stated = messages[2].content
    assert stated == (
        f"my last name is {PRIVATE_MASK} and I was born on {PRIVATE_MASK}, "
        f"{PRIVATE_MASK} you keep it? ₹7490 is rent"
    )
    # The price survives in the reply; the reply's "will" is this turn's, so it is masked.
    reply = messages[3].content
    assert "₹7490" in reply and "Will" not in reply and "will" not in reply
    # The model's next step: earlier turns untouched, this turn's user message masked.
    step_two = llm.sent[1]
    assert step_two[0]["content"] == earlier_user
    assert step_two[1]["content"] == earlier_reply
    assert "1990" not in json.dumps(step_two[2:]) and "Will" not in json.dumps(step_two[2:])
    tokens = "".join(e.text or "" for e in events if e.type == "token")
    assert "₹7490" in tokens


# --- #547: the reveal is the one place a value may appear (AC7) ---------------------------


class _ProseLLM:
    """Answers in prose and records everything the model was sent."""

    def __init__(self):
        self.sent: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.sent.append(
            json.dumps({"system": system_prompt, "messages": messages}, ensure_ascii=False)
        )
        yield ChatChunk(text="You can tap Show in Settings, Memory.")


async def _locked_cas_and_loan(db, user_id: str):
    """A locked CAS and a locked loan report, each listing one tried format (as in T3's tests)."""
    from datetime import datetime

    from app.domains.finance.capture import evidence, gmail_client, recipes
    from app.domains.finance.capture.models import (
        FinanceCasStatement,
        FinanceLoanReport,
        FinanceSourceRecord,
    )
    from app.domains.finance.capture.unlock_contract import (
        TriedFormat,
        WaitingOnPassword,
        dump_waiting_on,
    )
    from app.domains.finance.models import FinanceAccount

    async def record(message_id: str, dkim: str) -> str:
        await evidence.store_email(
            db,
            user_id,
            gmail_client.FetchedEmail(
                message_id=message_id,
                sender=f"Statements <statements@{dkim}>",
                subject="Your statement",
                received_at=datetime(2026, 11, 16, 6, 0),
                body_text="Your statement is attached.",
                dkim_domain=dkim,
            ),
        )
        await db.flush()
        return (
            (
                await db.execute(
                    select(FinanceSourceRecord).where(
                        FinanceSourceRecord.user_id == user_id,
                        FinanceSourceRecord.external_message_id == message_id,
                    )
                )
            )
            .scalar_one()
            .id
        )

    def tried(recipe: recipes.Recipe) -> TriedFormat:
        fields: list[str] = []
        for name in recipe.tokens:
            field = recipes.TOKENS[name].field
            if field and field not in fields:
                fields.append(field)
        return TriedFormat(
            format_id=recipe.id,
            label=recipes.label(recipe),
            source_url="https://example.com/password",
            fields_used=fields,  # type: ignore[arg-type]
        )

    cas_pan = recipes.Recipe("cas_pan_upper", ("PAN_UPPER",))
    loan_dob_mobile = recipes.Recipe("loan_dob_mobile4", ("DDMMYYYY", "MOBILE_LAST4"))
    db.add(
        FinanceCasStatement(
            user_id=user_id,
            source_record_id=await record("c1", "nsdl.co.in"),
            cas_kind="nsdl",
            status="needs_password",
            waiting_on=dump_waiting_on(
                WaitingOnPassword(cas_scope="cas:depository", tried=[tried(cas_pan)])
            ),
        )
    )
    loan = FinanceAccount(
        user_id=user_id, name="Bajaj Loan", kind="loan", institution="Bajaj Finserv", last4="4321"
    )
    db.add(loan)
    await db.flush()
    db.add(
        FinanceLoanReport(
            user_id=user_id,
            source_record_id=await record("l1", "bajajfinserv.in"),
            lender="Bajaj Finserv",
            account_id=loan.id,
            status="needs_password",
            received_at=datetime(2026, 11, 15, 6, 0),
            waiting_on=dump_waiting_on(
                WaitingOnPassword(account_id=loan.id, tried=[tried(loan_dob_mobile)])
            ),
        )
    )
    await db.flush()
    return cas_pan, loan, loan_dob_mobile


@pytest.mark.asyncio
async def test_a_revealed_value_reaches_only_the_reveal_response(client, db, sample_user, caplog):
    from app.main import app

    caplog.set_level(logging.DEBUG)
    headers = _headers(sample_user.id)
    await private.set_private(db, sample_user.id, "pan", None, PAN)
    await private.set_private(db, sample_user.id, "date_of_birth", None, "1987-11-03")
    await private.set_private(db, sample_user.id, "first_name", None, NAME)
    await _seed_other_facts(db, sample_user.id)
    cas_format, loan, loan_format = await _locked_cas_and_loan(db, sample_user.id)
    await db.commit()

    # Every seeded fact is revealed on its own row; the body is the one allowed place.
    listed = (await client.get("/api/memories?status=all", headers=headers)).json()["memories"]
    private_rows = [row for row in listed if row.get("private")]
    assert {row["private"]["field"] for row in private_rows} == {
        "pan",
        "date_of_birth",
        "first_name",
        "mobile",
        "card_last4",
        "customer_id",
        "statement_password",
    }
    reveals = []
    for row in private_rows:
        response = await client.post(f"/api/memories/{row['id']}/reveal", headers=headers)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        reveals.append(response)
        assert response.json()["value"], row["private"]["field"]
    revealed = {r.json()["value"] for r in reveals}
    assert PAN in revealed and NAME in revealed and CARD in revealed
    assert CUSTOMER in revealed and PASSWORD in revealed
    # Each sentinel pattern is carried by at least one reveal body.
    for pattern in LEAK_PATTERNS:
        assert any(pattern.search(UUID.sub("<id>", r.text)) for r in reveals), pattern.pattern

    # Tried formats: a CAS (PAN) and a loan (date of birth + mobile) reveal the built password.
    cas = await client.post(
        "/api/finance/unlock/reveal",
        headers=headers,
        json={"cas_scope": "cas:depository", "format_id": cas_format.id},
    )
    built = await client.post(
        "/api/finance/unlock/reveal",
        headers=headers,
        json={"account_id": loan.id, "format_id": loan_format.id},
    )
    for response in (cas, built):
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
    assert cas.json() == {"value": PAN, "missing": []}
    assert built.json()["value"] == "031119876780"  # pragma: allowlist secret
    assert _leaks(built.text) != [] and _leaks(cas.text) != []

    # Nothing logged a value, during the reveals or since.
    assert _leaks(caplog.text) == []

    # The memory read does not carry one after the reveals.
    after = await client.get("/api/memories?status=all", headers=headers)
    assert after.status_code == 200 and _leaks(after.text) == []

    # The next Assistant turn: the model is sent no value, and nothing stored carries one.
    llm = _ProseLLM()
    app.dependency_overrides[get_assistant_llm] = lambda: llm
    turn = await client.post(
        "/api/conversation/turn", headers=headers, json={"message": "what is my PAN?"}
    )
    assert turn.status_code == 200 and _leaks(turn.text) == []
    assert llm.sent and all(_leaks(sent) == [] for sent in llm.sent)
    assert "PAN: known" in llm.sent[-1]

    messages = (await db.execute(select(Message))).scalars().all()
    assert messages
    for message in messages:
        assert _leaks(message.content) == [], message.content
    for action in (await db.execute(select(AssistantAction))).scalars().all():
        assert _leaks(json.dumps(action.params)) == []
    for audit in (await db.execute(select(AiAuditLog))).scalars().all():
        assert _leaks(audit.input_summary) == []
        assert _leaks(json.dumps(audit.output_data)) == []
    conversation = await client.get("/api/conversation", headers=headers)
    assert _leaks(conversation.text) == []
    assert _leaks(caplog.text) == []
