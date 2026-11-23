"""The ``statement_unlock`` bell and its two answers, end to end (#543 T6).

Locked statements are stored with what they wait on (``waiting_on``) and a real
encrypted PDF. The answer endpoints are driven over HTTP; the capture pass they run
is the resolver's stand-in below (:class:`Resolver`), which builds passwords from
the owner's private facts with ``capture/recipes.py`` and opens the actual PDF, so a
statement opens only when the saved answer really is its password.

Every case also checks the hard rule: no value or password in any response, bell
item or log line.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.finance import statement_bell, unlock_answers
from app.domains.finance.capture import (
    card_statements,
    cas_pdf,
    evidence,
    gmail_client,
    recipes,
)
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceCasStatement,
    FinanceLoanReport,
    FinanceSourceRecord,
    StatementFormat,
)
from app.domains.finance.capture.unlock_contract import (
    TriedFormat,
    WaitingOnFact,
    WaitingOnPassword,
    dump_waiting_on,
)
from app.domains.finance.models import FinanceAccount
from app.domains.memory import private
from app.domains.suggestions.models import Suggestion
from tests.domains import finance_cas_fixtures as cas_fx

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
FIRST = "Kavya"
DOB = date(1990, 5, 14)
DOB_ISO = DOB.isoformat()
PAN = "ABCDE1234F"  # synthetic  # pragma: allowlist secret
SOURCE = "https://example.com/sbi-card-password"
TEXT = "SBI Card statement\nTotal amount due Rs 1,234.00\n"

NAME_DDMM = recipes.Recipe("hdfc_name4_ddmm_upper", ("NAME4_UPPER", "DDMM"))
DOB_FULL = recipes.Recipe("hdfc_dob_ddmmyyyy", ("DDMMYYYY",))
PAN_ONLY = recipes.Recipe("hdfc_pan_upper", ("PAN_UPPER",))


def _fields(recipe: recipes.Recipe) -> list[str]:
    out: list[str] = []
    for name in recipe.tokens:
        field = recipes.TOKENS[name].field
        if field and field not in out:
            out.append(field)
    return out


def _tried(recipe: recipes.Recipe, source: str | None = SOURCE) -> TriedFormat:
    return TriedFormat(
        format_id=recipe.id,
        label=recipes.label(recipe),
        source_url=source,
        fields_used=_fields(recipe),  # type: ignore[arg-type]
    )


class Resolver:
    """Stand-in for the capture pass: opens each requeued statement's real PDF.

    Tries, in order, the formats named by its ``formats`` (per issuer), the issuer's
    verified ``statement_formats`` and the account's private statement password.
    Still locked, it writes ``waiting_on`` the way the resolver does: the first
    missing fact of a format, else every format tried.
    """

    def __init__(self, formats: dict[str, list[recipes.Recipe]] | None = None):
        self.pdfs: dict[str, bytes] = {}
        self.formats = formats or {}
        self.runs = 0
        self.stuck = False  # keep every statement waiting on what it waited on

    async def __call__(self, db, user_id: str, kinds: frozenset[str], **_kwargs) -> None:
        self.runs += 1
        values = await private.private_values(db, user_id)
        models = {
            "card": FinanceCardStatement,
            "loan": FinanceLoanReport,
            "cas": FinanceCasStatement,
        }
        for kind in kinds:
            model = models[kind]
            rows = (
                await db.execute(
                    select(model).where(model.user_id == user_id, model.status == "pending")
                )
            ).scalars()
            for row in list(rows):
                await self._read(db, kind, row, values)
        await db.commit()

    async def _read(self, db, kind: str, row, values: private.PrivateFacts) -> None:
        if self.stuck:
            row.status = "needs_password"
            return
        # The keys real capture uses (card_statements.format_issuer, the loan signer).
        if kind == "card":
            account = await db.get(FinanceAccount, row.account_id)
            issuer = card_statements.format_issuer(row, account.institution or "")
        else:
            issuer = row.lender if kind == "loan" else "cas"
        scope = row.account_id if kind != "cas" else statement_bell.cas_scope_of(row.cas_kind)
        facts = recipes.Facts()
        for name in ("first_name", "last_name", "pan", "mobile"):
            if getattr(values, name):
                facts[name] = getattr(values, name)
        if values.date_of_birth:
            facts["date_of_birth"] = values.date_of_birth
        known = list(self.formats.get(issuer, []))
        verified = (
            await db.execute(
                select(StatementFormat).where(
                    StatementFormat.issuer == issuer,
                    StatementFormat.kind == kind,
                    StatementFormat.status == "verified",
                )
            )
        ).scalars()
        known += [recipes.Recipe(f.id, tuple(f.recipe)) for f in verified]
        candidates: list[tuple[str, str]] = []
        tried: list[TriedFormat] = []
        missing: str | None = None
        for recipe in known:
            built = recipes.build_all(recipe, facts, recipes.Context())
            if isinstance(built, recipes.Missing):
                missing = missing or (built.fields[0] if built.fields else None)
                continue
            tried.append(_tried(recipe))
            candidates += [(recipe.id, password) for password in built]
        own = values.statement_password.get(scope or "")
        if own:
            candidates.append(("own", own))
        try:
            cas_pdf.open_statement(self.pdfs[row.id], candidates)
        except (cas_pdf.PdfPasswordRequired, cas_pdf.PdfWrongPassword):
            row.status = "wrong_password" if own else "needs_password"
            if missing:
                row.waiting_on = dump_waiting_on(WaitingOnFact(field=missing))
            elif kind == "cas":
                row.waiting_on = dump_waiting_on(WaitingOnPassword(cas_scope=scope, tried=tried))
            else:
                row.waiting_on = dump_waiting_on(WaitingOnPassword(account_id=scope, tried=tried))
        else:
            row.status = "ok"
            row.waiting_on = None


@pytest.fixture
def resolver(monkeypatch):
    fake = Resolver()
    monkeypatch.setattr(unlock_answers, "run_pass", fake)
    return fake


@pytest.fixture
async def owner(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "unlock@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    await db.commit()
    # A plain id holder: tests expire the session, and an expired ORM row would reload.
    return SimpleNamespace(id=body["user"]["id"])


async def _account(db, user_id: str, name: str, kind: str, institution: str, last4: str):
    account = FinanceAccount(
        user_id=user_id, name=name, kind=kind, institution=institution, last4=last4
    )
    db.add(account)
    await db.flush()
    return account


async def _record(db, user_id: str, message_id: str, dkim: str) -> str:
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
    record = (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.external_message_id == message_id,
            )
        )
    ).scalar_one()
    return record.id


async def _card_statement(
    db, resolver, user_id, account, message_id, *, password, waiting_on, issuer="sbi"
):
    row = FinanceCardStatement(
        user_id=user_id,
        source_record_id=await _record(db, user_id, message_id, "sbicard.com"),
        issuer=issuer,
        account_id=account.id,
        status="needs_password",
        received_at=datetime(2026, 11, 16, 6, 0),
        waiting_on=dump_waiting_on(waiting_on),
    )
    db.add(row)
    await db.flush()
    resolver.pdfs[row.id] = cas_fx.make_pdf(TEXT, password=password)
    return row


async def _loan_report(db, resolver, user_id, account, message_id, *, password, waiting_on):
    row = FinanceLoanReport(
        user_id=user_id,
        source_record_id=await _record(db, user_id, message_id, "bajajfinserv.in"),
        lender="Bajaj Finserv",
        account_id=account.id,
        status="needs_password",
        received_at=datetime(2026, 11, 15, 6, 0),
        waiting_on=dump_waiting_on(waiting_on),
    )
    db.add(row)
    await db.flush()
    resolver.pdfs[row.id] = cas_fx.make_pdf(TEXT, password=password)
    return row


async def _items(db, user_id: str, status: str | None = "pending") -> list[Suggestion]:
    query = select(Suggestion).where(
        Suggestion.user_id == user_id, Suggestion.type == "statement_unlock"
    )
    if status:
        query = query.where(Suggestion.status == status)
    return list((await db.execute(query.order_by(Suggestion.created_at))).scalars().all())


def _no_secret(*texts: str, secrets: tuple[str, ...]) -> None:
    for text in texts:
        for secret in secrets:
            assert secret not in text


async def _refresh_all(db, *rows) -> None:
    for row in rows:
        await db.refresh(row)


# --- The bell items (AC6, AC13) ---------------------------------------------------------


async def test_statements_waiting_on_one_fact_raise_one_item_naming_it(db, owner, resolver):
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    loan = await _account(db, owner.id, "Bajaj Finserv loan", "loan", "Bajaj Finserv", "4760")
    dob = WaitingOnFact(field="date_of_birth")
    await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=dob)
    await _card_statement(db, resolver, owner.id, card, "m2", password="x", waiting_on=dob)
    await _loan_report(db, resolver, owner.id, loan, "l1", password="x", waiting_on=dob)
    await _loan_report(
        db, resolver, owner.id, loan, "l2", password="x", waiting_on=WaitingOnFact(field="pan")
    )

    assert await statement_bell.sync_statement_password_bell(db, owner.id) is True
    items = {item.parsed_data["key"]: item for item in await _items(db, owner.id)}
    assert set(items) == {"date_of_birth:", "pan:"}

    dob_item = items["date_of_birth:"]
    assert dob_item.parsed_data["need"] == "fact"
    assert dob_item.parsed_data["field"] == "date_of_birth"
    assert dob_item.parsed_data["label"] == "Your date of birth"
    assert len(dob_item.parsed_data["statements"]) == 3
    assert (
        dob_item.body_text
        == "Your date of birth: your SBI Card Elite statement and 1 more open with it"
    )
    assert items["pan:"].body_text == "Your PAN: your Bajaj Finserv loan statement opens with it"

    # A second sync with nothing changed is a no-op: still one item per fact.
    assert await statement_bell.sync_statement_password_bell(db, owner.id) is False
    assert len(await _items(db, owner.id)) == 2


async def test_a_password_item_explains_the_formats_tried(db, owner, resolver):
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    need = WaitingOnPassword(account_id=card.id, tried=[_tried(NAME_DDMM)])
    await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=need)

    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    data = item.parsed_data
    assert data["need"] == "password" and data["key"] == card.id
    assert data["account_id"] == card.id and data["kind"] == "card"
    assert data["account_name"] == "SBI Card Elite"
    [tried] = data["tried"]
    assert tried["label"] == recipes.label(NAME_DDMM)
    assert tried["source_url"] == SOURCE
    assert tried["fields_used"] == ["first_name", "last_name", "date_of_birth"] or set(
        tried["fields_used"]
    ) >= {"first_name", "date_of_birth"}
    assert item.body_text == "SBI Card Elite statement didn't open with the format Jarvis tried"


async def test_a_statement_locked_before_543_asks_for_its_account_password(db, owner, resolver):
    card = await _account(db, owner.id, "HDFC Regalia", "credit_card", "HDFC Bank", "1234")
    await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=None)

    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    assert item.parsed_data["need"] == "password"
    assert item.parsed_data["tried"] == []
    assert item.body_text == "Statement password needed: HDFC Regalia"


async def test_a_password_item_carries_the_institution_as_the_customer_id_scope(
    db, owner, resolver
):
    """W2fix item 5: a row queued before #543 holds "sbi"; the item names the institution
    the resolver matches a customer ID by ("SBI Card"), and keeps ``issuer`` for display."""
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=None)

    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    assert item.parsed_data["institution"] == "SBI Card"
    assert item.parsed_data["issuer"] == "sbi"


async def test_items_resolve_when_nothing_waits_and_a_dismissal_sticks(db, owner, resolver):
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    dob = WaitingOnFact(field="date_of_birth")
    pan = WaitingOnFact(field="pan")
    first = await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=dob)
    await _card_statement(db, resolver, owner.id, card, "m2", password="x", waiting_on=pan)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    items = {item.parsed_data["key"]: item for item in await _items(db, owner.id)}

    # The owner dismisses the PAN item; it is never raised again.
    items["pan:"].status = "dismissed"
    # The date-of-birth statement opened.
    first.status = "ok"
    first.waiting_on = None
    await db.flush()
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await _refresh_all(db, *items.values())
    assert items["date_of_birth:"].status == "approved"
    assert items["date_of_birth:"].parsed_data["resolved_by"] == "system"
    assert items["pan:"].status == "dismissed"

    # The need comes back: the resolved item re-opens; the dismissed one stays.
    first.status = "needs_password"
    first.waiting_on = dump_waiting_on(dob)
    await db.flush()
    await statement_bell.sync_statement_password_bell(db, owner.id)
    pending = await _items(db, owner.id)
    assert [item.parsed_data["key"] for item in pending] == ["date_of_birth:"]
    assert pending[0].id == items["date_of_birth:"].id


async def test_an_archived_accounts_statements_raise_nothing(db, owner, resolver):
    card = await _account(db, owner.id, "Old card", "credit_card", "SBI Card", "5678")
    card.is_archived = True
    dob = WaitingOnFact(field="date_of_birth")
    await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=dob)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    assert await _items(db, owner.id) == []


# --- The fact answer (AC7, AC14) --------------------------------------------------------


def _ddmmyyyy(day: date) -> str:
    return day.strftime("%d%m%Y")


async def test_saving_the_fact_opens_every_statement_waiting_on_it(
    db, client, owner, resolver, caplog
):
    caplog.set_level(logging.DEBUG)
    resolver.formats = {"SBI Card": [DOB_FULL], "Bajaj Finserv": [DOB_FULL]}
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    loan = await _account(db, owner.id, "Bajaj Finserv loan", "loan", "Bajaj Finserv", "4760")
    dob = WaitingOnFact(field="date_of_birth")
    password = _ddmmyyyy(DOB)
    a = await _card_statement(db, resolver, owner.id, card, "m1", password=password, waiting_on=dob)
    b = await _loan_report(db, resolver, owner.id, loan, "l1", password=password, waiting_on=dob)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"opened": 2, "still_waiting": 0}
    assert resolver.runs == 1

    await _refresh_all(db, a, b, item)
    assert (a.status, b.status) == ("ok", "ok")
    assert item.status == "approved" and item.parsed_data["resolved_by"] == "system"
    state = await private.private_state(db, owner.id)
    assert [(s.field, s.label) for s in state] == [("date_of_birth", "Date of birth")]
    _no_secret(
        response.text,
        str(item.parsed_data),
        item.body_text,
        caplog.text,
        secrets=(DOB_ISO, password, "14/05/1990"),
    )


async def test_a_saved_fact_that_still_does_not_open_asks_for_the_password(
    db, client, owner, resolver
):
    resolver.formats = {"SBI Card": [DOB_FULL]}
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    dob = WaitingOnFact(field="date_of_birth")
    row = await _card_statement(
        db,
        resolver,
        owner.id,
        card,
        "m1",
        password="not-a-dob",  # pragma: allowlist secret
        waiting_on=dob,
    )
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )
    assert response.json() == {"opened": 0, "still_waiting": 1}

    await _refresh_all(db, row)
    assert row.status == "needs_password"
    [item] = await _items(db, owner.id)
    # The fact item cleared; the explanation names the format and the fact it used (AC13).
    assert item.parsed_data["need"] == "password"
    [tried] = item.parsed_data["tried"]
    assert tried["format_id"] == DOB_FULL.id
    assert tried["fields_used"] == ["date_of_birth"]
    assert tried["source_url"] == SOURCE
    assert DOB_ISO not in str(item.parsed_data)


async def test_a_fact_item_that_comes_back_says_the_statement_still_did_not_open(
    db, client, owner, resolver
):
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    dob = WaitingOnFact(field="date_of_birth")
    await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=dob)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()
    resolver.stuck = True

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )
    assert response.json() == {"opened": 0, "still_waiting": 1}
    [item] = await _items(db, owner.id)
    assert item.parsed_data["still_locked"] is True
    assert item.body_text == "Your date of birth: your SBI Card Elite statement still didn't open"


async def test_fixing_a_fact_from_the_explanation_retries_at_once(db, client, owner, resolver):
    resolver.formats = {"SBI Card": [DOB_FULL]}
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    await private.set_private(db, owner.id, "date_of_birth", None, "1990-05-15")  # wrong day
    need = WaitingOnPassword(account_id=card.id, tried=[_tried(DOB_FULL)])
    row = await _card_statement(
        db, resolver, owner.id, card, "m1", password=_ddmmyyyy(DOB), waiting_on=need
    )
    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )
    assert response.json() == {"opened": 1, "still_waiting": 0}
    await _refresh_all(db, row, item)
    assert row.status == "ok"
    assert item.status == "approved"


async def test_a_fact_save_leaves_statements_waiting_on_other_facts_alone(
    db, client, owner, resolver
):
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    pan = WaitingOnFact(field="pan")
    row = await _card_statement(db, resolver, owner.id, card, "m1", password="x", waiting_on=pan)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )
    assert response.json() == {"opened": 0, "still_waiting": 0}
    assert resolver.runs == 0
    await _refresh_all(db, row)
    assert row.status == "needs_password"


async def test_a_bad_fact_is_refused_naming_the_field_only(db, client, owner, resolver):
    for body, field in (
        ({"field": "date_of_birth", "value": "31-02-1990"}, "date_of_birth"),
        ({"field": "pan", "value": "NOTAPAN99"}, "pan"),
    ):
        response = await client.post("/api/finance/unlock/fact", json=body)
        assert response.status_code == 400
        assert response.json()["detail"] == f"{field} is not valid."
        assert body["value"] not in response.text
    # A request-shape refusal never echoes the value either.
    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "statement_password", "value": "hunter22"}
    )
    assert response.status_code == 422
    assert "hunter22" not in response.text
    overlong = "Q" * 200
    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "first_name", "value": overlong}
    )
    assert response.status_code == 422
    assert overlong not in response.text
    assert await private.private_state(db, owner.id) == []


# --- The password answer (AC9, AC15, AC16) ---------------------------------------------------


async def _facts(db, user_id: str) -> None:
    await private.set_private(db, user_id, "first_name", None, FIRST)
    await private.set_private(db, user_id, "date_of_birth", None, DOB_ISO)
    await private.set_private(db, user_id, "pan", None, PAN)


async def test_a_password_a_recipe_rebuilds_teaches_the_format_and_is_not_kept(
    db, client, owner, resolver, caplog
):
    caplog.set_level(logging.DEBUG)
    await _facts(db, owner.id)
    # Search said PAN; the statement actually opens with NAME4 + DDMM (AC16).
    research = StatementFormat(
        issuer="SBI Card",
        kind="card",
        recipe=list(PAN_ONLY.tokens),
        label=recipes.label(PAN_ONLY),
        source_url=SOURCE,
        origin="research",
        status="candidate",
    )
    db.add(research)
    await db.flush()
    resolver.formats = {"SBI Card": [recipes.Recipe(research.id, PAN_ONLY.tokens)]}
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    typed = "KAVY1405"  # pragma: allowlist secret
    tried = TriedFormat(
        format_id=research.id,
        label=research.label,
        source_url=SOURCE,
        fields_used=["pan"],
    )
    need = WaitingOnPassword(account_id=card.id, tried=[tried])
    row = await _card_statement(db, resolver, owner.id, card, "m1", password=typed, waiting_on=need)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/password", json={"account_id": card.id, "password": typed}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["opened"] == 1
    assert body["corrected_fact"] is None
    assert body["learned_format"]["label"] == recipes.label(NAME_DDMM)

    formats = (
        (await db.execute(select(StatementFormat).where(StatementFormat.issuer == "SBI Card")))
        .scalars()
        .all()
    )
    learned = [f for f in formats if f.origin == "learned"]
    assert [(f.recipe, f.status, f.kind) for f in learned] == [
        (["NAME4_UPPER", "DDMM"], "verified", "card")
    ]
    assert learned[0].verified_at is not None
    research_row = next(f for f in formats if f.id == research.id)
    assert research_row.status == "candidate"  # the search's format is not promoted
    assert (await private.private_values(db, owner.id)).statement_password == {}
    await _refresh_all(db, row, item)
    assert row.status == "ok" and item.status == "approved"
    _no_secret(response.text, caplog.text, secrets=(typed, FIRST, DOB_ISO, PAN))

    # The next statement from that issuer opens without asking.
    resolver.formats = {}
    nxt = await _card_statement(db, resolver, owner.id, card, "m2", password=typed, waiting_on=None)
    nxt.status = "pending"
    await db.commit()
    await resolver(db, owner.id, frozenset({"card"}))
    await _refresh_all(db, nxt)
    assert nxt.status == "ok"

    # Teaching the same format again does not add a second row.
    again = await _card_statement(
        db,
        resolver,
        owner.id,
        card,
        "m3",
        password="zz-other",  # pragma: allowlist secret
        waiting_on=need,
    )
    await db.commit()
    await client.post(
        "/api/finance/unlock/password", json={"account_id": card.id, "password": typed}
    )
    rows = (
        (
            await db.execute(
                select(StatementFormat).where(
                    StatementFormat.issuer == "SBI Card", StatementFormat.origin == "learned"
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    del again


async def test_a_password_one_fact_off_corrects_that_fact_with_undo(db, client, owner, resolver):
    await _facts(db, owner.id)
    resolver.formats = {"SBI Card": [NAME_DDMM]}
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    need = WaitingOnPassword(account_id=card.id, tried=[_tried(NAME_DDMM)])
    typed = "KAVY1505"  # the day of birth is the 15th, not the 14th  # pragma: allowlist secret
    row = await _card_statement(db, resolver, owner.id, card, "m1", password=typed, waiting_on=need)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()
    [before] = [s for s in await private.private_state(db, owner.id) if s.field == "date_of_birth"]

    response = await client.post(
        "/api/finance/unlock/password", json={"account_id": card.id, "password": typed}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["opened"] == 1
    assert body["learned_format"] is None
    assert body["corrected_fact"] == {
        "memory_id": before.memory_id,
        "field": "date_of_birth",
        "label": "Date of birth",
    }
    _no_secret(response.text, secrets=(typed, "1990-05-15", DOB_ISO))

    values = await private.private_values(db, owner.id)
    assert values.date_of_birth == date(1990, 5, 15)
    assert values.statement_password == {}
    assert (await db.execute(select(StatementFormat))).scalars().all() == []  # format kept as is
    await _refresh_all(db, row)
    assert row.status == "ok"

    # Undo: restoring the replaced row brings the old value back.
    undo = await client.post(f"/api/memories/{before.memory_id}/restore")
    assert undo.status_code == 200, undo.text
    _no_secret(undo.text, secrets=(DOB_ISO, "1990-05-15"))
    assert (await private.private_values(db, owner.id)).date_of_birth == DOB


async def test_a_password_no_recipe_explains_is_kept_on_that_account_only(
    db, client, owner, resolver
):
    await _facts(db, owner.id)
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    other = await _account(db, owner.id, "HDFC Regalia", "credit_card", "HDFC Bank", "1234")
    typed = "zz-unguessable-9"  # pragma: allowlist secret
    need = WaitingOnPassword(account_id=card.id, tried=[_tried(NAME_DDMM)])
    row = await _card_statement(db, resolver, owner.id, card, "m1", password=typed, waiting_on=need)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/password", json={"account_id": card.id, "password": typed}
    )
    assert response.json() == {"opened": 1, "learned_format": None, "corrected_fact": None}
    values = await private.private_values(db, owner.id)
    assert values.statement_password == {card.id: typed}
    assert other.id not in values.statement_password
    labels = [s.label for s in await private.private_state(db, owner.id)]
    assert "SBI Card Elite statement password" in labels
    assert (await db.execute(select(StatementFormat))).scalars().all() == []
    await _refresh_all(db, row)
    assert row.status == "ok"
    assert await _items(db, owner.id) == []


async def test_a_cas_password_is_kept_on_its_scope(db, client, owner, resolver):
    typed = "cas-own-pass"  # pragma: allowlist secret
    record = await _record(db, owner.id, "c1", "nsdl.co.in")
    cas = FinanceCasStatement(
        user_id=owner.id,
        source_record_id=record,
        cas_kind="nsdl",
        status="needs_password",
        waiting_on=dump_waiting_on(WaitingOnPassword(cas_scope="cas:depository")),
    )
    db.add(cas)
    await db.flush()
    resolver.pdfs[cas.id] = cas_fx.make_pdf(TEXT, password=typed)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    [item] = await _items(db, owner.id)
    assert item.parsed_data["cas_scope"] == "cas:depository"
    assert item.parsed_data["account_name"] == "NSDL / CDSL CAS"
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/password", json={"cas_scope": "cas:depository", "password": typed}
    )
    assert response.json()["opened"] == 1
    values = await private.private_values(db, owner.id)
    assert values.statement_password == {"cas:depository": typed}
    await _refresh_all(db, cas)
    assert cas.status == "ok"


async def test_a_password_for_someone_elses_account_is_not_found(db, client, owner, resolver):
    other = User(email="other@example.com", name="Other", password_hash="x")
    db.add(other)
    await db.flush()
    theirs = (await _account(db, other.id, "Their card", "credit_card", "SBI Card", "9999")).id
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/password", json={"account_id": theirs, "password": "abc12345"}
    )
    assert response.status_code == 404
    assert "abc12345" not in response.text
    both = await client.post(
        "/api/finance/unlock/password",
        json={"account_id": theirs, "cas_scope": "cas:rta", "password": "abc12345"},
    )
    assert both.status_code == 422
    assert "abc12345" not in both.text
    assert await private.private_state(db, owner.id) == []


# --- W1fix: capture's keys and facts, settled passes, no research in the request -------------


async def test_a_learned_card_format_is_filed_under_the_key_capture_reads(
    db, client, owner, resolver
):
    """Items 3 and 4: the issuer key and the customer-ID institution come from the
    newest statement's DKIM signer (as capture builds them), not the account's own
    institution, and the customer ID matches its institution case-insensitively."""
    card = await _account(db, owner.id, "Elite", "credit_card", "Some Other Name", "5678")
    await private.set_private(db, owner.id, "customer_id", "sbi card", "CUST98765")
    typed = "CUST98765"  # pragma: allowlist secret
    need = WaitingOnPassword(account_id=card.id, tried=[])
    # The statement came from sbicard.com: capture keys its formats "SBI Card".
    await _card_statement(db, resolver, owner.id, card, "m1", password=typed, waiting_on=need)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/password", json={"account_id": card.id, "password": typed}
    )

    assert response.status_code == 200, response.text
    assert response.json()["learned_format"] is not None
    assert typed not in response.text
    learned = (
        (await db.execute(select(StatementFormat).where(StatementFormat.origin == "learned")))
        .scalars()
        .all()
    )
    assert [(f.issuer, f.recipe) for f in learned] == [
        (
            card_statements.format_issuer(SimpleNamespace(issuer="sbi"), "SBI Card"),
            ["CUSTOMER_ID"],
        )
    ]
    assert learned[0].issuer == "SBI Card"
    assert (await private.private_values(db, owner.id)).statement_password == {}


async def test_answer_password_builds_facts_with_captures_builder(
    db, client, owner, resolver, monkeypatch
):
    """Item 4: the answer sees exactly the facts capture's ``unlock.facts_for`` builds."""
    from app.domains.finance.capture import unlock

    seen: list[dict] = []
    real = unlock.facts_for

    def spy(values, *, account_id=None, institution=None):
        seen.append({"account_id": account_id, "institution": institution})
        return real(values, account_id=account_id, institution=institution)

    monkeypatch.setattr(unlock, "facts_for", spy)
    card = await _account(db, owner.id, "Elite", "credit_card", "Some Other Name", "5678")
    need = WaitingOnPassword(account_id=card.id, tried=[])
    typed = "zz-9"  # pragma: allowlist secret
    await _card_statement(db, resolver, owner.id, card, "m1", password=typed, waiting_on=need)
    await db.commit()

    await client.post(
        "/api/finance/unlock/password", json={"account_id": card.id, "password": typed}
    )

    assert seen == [{"account_id": card.id, "institution": "SBI Card"}]


async def test_a_busy_pass_never_says_still_didnt_open(db, client, owner, monkeypatch):
    """Item 5: a pass that did not read the requeued statements leaves the item alone."""

    async def busy(db, user_id, kinds, **_kwargs):
        return False  # a background pass for this owner was in flight

    monkeypatch.setattr(unlock_answers, "run_pass", busy)
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    dob = WaitingOnFact(field="date_of_birth")
    row = await _card_statement(db, Resolver(), owner.id, card, "m1", password="x", waiting_on=dob)
    row.status = "needs_password"
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )

    assert response.json() == {"opened": 0, "still_waiting": 1}
    items = await _items(db, owner.id)
    assert all(not item.parsed_data.get("still_locked") for item in items)


async def test_a_pass_that_leaves_a_statement_pending_never_says_still_didnt_open(
    db, client, owner, monkeypatch
):
    """Item 5: a pass that ran but did not reach a statement (budget) leaves the item."""

    async def partial(db, user_id, kinds, **_kwargs):
        return True  # ran, but read nothing (the statement stays pending)

    monkeypatch.setattr(unlock_answers, "run_pass", partial)
    card = await _account(db, owner.id, "SBI Card Elite", "credit_card", "SBI Card", "5678")
    dob = WaitingOnFact(field="date_of_birth")
    await _card_statement(db, Resolver(), owner.id, card, "m1", password="x", waiting_on=dob)
    await statement_bell.sync_statement_password_bell(db, owner.id)
    await db.commit()

    response = await client.post(
        "/api/finance/unlock/fact", json={"field": "date_of_birth", "value": DOB_ISO}
    )

    assert response.json() == {"opened": 0, "still_waiting": 1}
    items = await _items(db, owner.id)
    assert all(not item.parsed_data.get("still_locked") for item in items)


async def test_the_request_pass_never_researches_and_reports_busy(db, owner, monkeypatch):
    """Item 6: the inline passes run with ``researcher=None``; a busy one is reported."""
    from app.domains.finance.capture import cas_import, loan_report

    calls: list[tuple[str, dict]] = []

    def fake(kind, status):
        async def run(db, user_id, **kwargs):
            calls.append((kind, kwargs))
            return SimpleNamespace(status=status)

        return run

    monkeypatch.setattr(card_statements, "process_statements", fake("card", "done"))
    monkeypatch.setattr(loan_report, "process_statements", fake("loan", "busy"))
    monkeypatch.setattr(cas_import, "process_statements", fake("cas", "done"))

    settled = await unlock_answers.run_pass(db, owner.id, frozenset({"card", "loan", "cas"}))

    assert settled is False
    assert calls == [
        ("card", {"researcher": None}),
        ("loan", {"researcher": None}),
        ("cas", {"researcher": None}),
    ]
    calls.clear()
    assert await unlock_answers.run_pass(db, owner.id, frozenset({"card"})) is True
