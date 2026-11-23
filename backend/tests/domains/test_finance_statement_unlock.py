"""The statement unlock resolver end to end (#543): card, loan and CAS passes.

Each case saves the owner's private facts in Memory (``memory.private``), stores a
statement email as the sync does, and runs the capture pass with a fetcher that
returns a fixture PDF encrypted with a known password and a fake
``FormatResearcher``. Assertions are on what opened, what the format store and the
account remember, what the statement waits on, and that no fact or password reaches
a log, a stored row or the research request.
"""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

import tests.domains.test_finance_card_statements as card_t
import tests.domains.test_finance_holdings as cas_t
import tests.domains.test_finance_loan_report as loan_t
from app.core.models import User
from app.domains.finance.capture import (
    card_statements,
    cas_import,
    loan_report,
    recipes,
    unlock,
)
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceCasStatement,
    FinanceLoanReport,
    StatementFormat,
)
from app.domains.finance.capture.unlock_contract import ResearchedRecipe
from app.domains.memory.private import private_values, set_private
from tests.domains import finance_card_fixtures as card_fx
from tests.domains import finance_cas_fixtures as cas_fx
from tests.domains import finance_loan_fixtures as loan_fx

MOBILE = "9876543210"
# NAME4_LOWER + YYYY for the fake owner: in no seed table, so only research finds it.
RESEARCHED_PASSWORD = "zorb1991"  # pragma: allowlist secret
SOURCE = "https://lender.example/statement-password"
SECRETS = (*card_fx.FAKE_SECRETS, MOBILE, RESEARCHED_PASSWORD, "ZORB1991")


class FakeResearcher:
    """Returns recorded recipes; records every request it receives."""

    def __init__(self, *found: tuple[str, ...]):
        self.found = [
            ResearchedRecipe(tokens=tokens, source_url=SOURCE, quote="the format")
            for tokens in found
        ]
        self.calls: list[tuple] = []

    async def research(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return list(self.found)


class BrokenResearcher:
    def __init__(self):
        self.calls = 0

    async def research(self, issuer, kind):
        self.calls += 1
        raise RuntimeError("search is down")


# Card passes read statements with the model (#543 T11): the recorded readings.
card_llm = card_t.card_llm


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    async def inline_only(user_id):
        return None

    monkeypatch.setattr(card_statements, "run_user_import", inline_only)
    monkeypatch.setattr(loan_report, "run_user_import", inline_only)
    monkeypatch.setattr(cas_import, "run_user_import", inline_only)
    monkeypatch.setattr(unlock, "default_researcher", lambda: None)


@pytest.fixture
def bell_syncs(monkeypatch):
    from app.domains.finance import statement_bell

    calls: list[str] = []

    async def record(db, user_id):
        calls.append(user_id)
        return False

    monkeypatch.setattr(statement_bell, "sync_statement_password_bell", record)
    return calls


async def _owner(db, email="owner@example.com") -> User:
    user = User(email=email, password_hash="x", name="Owner")
    db.add(user)
    await db.commit()
    await card_t._connect(db, user.id)
    return user


async def _facts(db, user_id, *, mobile=True, **over) -> None:
    values = {
        "first_name": card_fx.FAKE_FIRST,
        "last_name": card_fx.FAKE_LAST,
        "date_of_birth": card_fx.FAKE_DOB_ISO,
        "pan": card_fx.FAKE_PAN,
        "mobile": MOBILE if mobile else None,
        **over,
    }
    for name, value in values.items():
        if value is not None:
            await set_private(db, user_id, name, None, value)
    await db.commit()


async def _formats(db, issuer: str | None = None) -> list[StatementFormat]:
    query = select(StatementFormat).order_by(StatementFormat.created_at, StatementFormat.id)
    if issuer:
        query = query.where(StatementFormat.issuer == issuer)
    rows = list((await db.execute(query)).scalars().all())
    for row in rows:
        await db.refresh(row)
    return rows


async def _home_report(db, user_id, message_id="h1", **email):
    await loan_t._arrive(db, user_id, loan_t._home(message_id, **email))


async def _run_loans(db, user_id, pdfs, researcher=None):
    fetcher = loan_t.Fetcher(pdfs)
    llm = loan_t.FakeLLM({loan_fx.HOME_ACCOUNT: loan_fx.HOME_READING})
    result = await loan_report.process_statements(
        db, user_id, llm=llm, fetcher=fetcher, researcher=researcher
    )
    return result, llm


async def _loan_report(db, user_id) -> FinanceLoanReport:
    row = (
        (await db.execute(select(FinanceLoanReport).where(FinanceLoanReport.user_id == user_id)))
        .scalars()
        .one()
    )
    await db.refresh(row)
    return row


# --- AC3: a known issuer with every fact saved -------------------------------------


async def test_a_seed_format_opens_a_card_statement_with_no_research_and_no_question(
    db, bell_syncs, caplog
):
    caplog.set_level(logging.DEBUG)
    owner = await _owner(db)
    await _facts(db, owner.id)
    await card_t._arrive(db, owner.id, card_t._email("m1"))
    researcher = FakeResearcher(("NAME4_LOWER", "YYYY"))
    report = await card_statements.process_statements(
        db,
        owner.id,
        fetcher=card_t.Fetcher({"att-m1": card_t._hdfc_pdf()}),
        researcher=researcher,
    )
    assert report.by_status == {"ok": 1}
    assert researcher.calls == []  # no web lookup
    statement = await card_t._statement(db, owner.id, "m1")
    assert statement.waiting_on is None
    card = await card_t._card(db)
    assert card.statement_pattern_id == "hdfc_name4_ddmm_upper"
    assert await card_statements.questions(db, owner.id) == []
    assert await _formats(db) == []  # a seed format needs no row
    assert not any(secret in caplog.text for secret in SECRETS)


async def test_the_remembered_format_is_tried_first(db):
    owner = await _owner(db)
    await _facts(db, owner.id)
    private = await private_values(db, owner.id)
    resolver = await unlock.prepare(
        db,
        None,
        kind="card",
        issuer="HDFC Bank",
        private=private,
        issuer_seed=recipes.seed_for_issuer("hdfc"),
        remembered="hdfc_dob_ddmmyyyy",
        context=recipes.Context(card_last4="1234"),
    )
    assert resolver.candidates()[0] == ("hdfc_dob_ddmmyyyy", "07031991")
    assert "07031991" not in repr(resolver) and card_fx.FAKE_FIRST not in str(resolver)
    assert f"{resolver}" == "Unlock(<hidden>)"


# --- AC2: facts and passwords moved from the Statement identity still open -----------


async def test_migrated_facts_and_remembered_formats_still_open_without_a_question(db, bell_syncs):
    owner = await _owner(db)
    await _facts(db, owner.id, mobile=False)
    await card_t._arrive(db, owner.id, card_t._email("m1"))
    # A card statement that opened before (pattern remembered on the card) opens again.
    fetcher = card_t.Fetcher({"att-m1": card_t._hdfc_pdf()})
    first = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert first.by_status == {"ok": 1}
    card = await card_t._card(db)
    assert card.statement_pattern_id == "hdfc_name4_ddmm_upper"

    # A card's own typed password, moved to its private statement_password, opens its PDF.
    own = "typed-by-owner-1"  # pragma: allowlist secret
    await set_private(db, owner.id, "statement_password", card.id, own)
    await db.commit()
    await card_t._arrive(db, owner.id, card_t._email("m2", received=datetime(2026, 12, 16, 6, 0)))
    second = await card_statements.process_statements(
        db, owner.id, fetcher=card_t.Fetcher({"att-m2": card_t._hdfc_pdf(password=own)})
    )
    assert second.by_status == {"duplicate": 1}  # opened and read: the same cycle as m1
    assert (await card_t._statement(db, owner.id, "m2")).waiting_on is None

    # Both CAS passwords moved to private facts open their statements.
    rta_password = "my-cams-pass"  # pragma: allowlist secret
    await set_private(db, owner.id, "statement_password", "cas:rta", rta_password)
    await db.commit()
    await cas_t._arrive(db, owner.id, cas_t._email("cams1", dkim="camsonline.com"))
    result = await cas_import.process_statements(
        db,
        owner.id,
        fetcher=cas_t.Fetcher(
            {"att-cams1": cas_fx.make_pdf(cas_fx.CAMS_CAS, password=rta_password)}
        ),
    )
    assert result.by_status == {"ok": 1}
    assert await card_statements.questions(db, owner.id) == []


async def test_a_depository_cas_opens_by_the_pan_format(db, bell_syncs):
    owner = await _owner(db)
    await set_private(db, owner.id, "pan", None, cas_fx.PAN)
    await db.commit()
    await cas_t._arrive(db, owner.id, cas_t._email("cas1"))
    result = await cas_import.process_statements(
        db,
        owner.id,
        fetcher=cas_t.Fetcher({"att-cas1": cas_fx.make_pdf(cas_fx.NSDL_ECAS, password=cas_fx.PAN)}),
    )
    assert result.by_status == {"ok": 1}
    assert bell_syncs == [owner.id]  # the CAS pass mirrors the bell too


# --- AC4: an issuer with no known format is looked up -------------------------------


async def test_an_unknown_lender_is_researched_and_its_recipe_opens_the_report(
    db, bell_syncs, caplog
):
    caplog.set_level(logging.DEBUG)
    owner = await _owner(db)
    await _facts(db, owner.id)
    await _home_report(db, owner.id)
    researcher = FakeResearcher(("NAME4_LOWER", "YYYY"), ("PAN_UPPER", "DDMM"))
    result, llm = await _run_loans(
        db,
        owner.id,
        {"att-h1": loan_t._pdf(loan_fx.HOME_TEXT, password=RESEARCHED_PASSWORD)},
        researcher,
    )
    assert result.by_status == {"ok": 1}
    # The request carries only the issuer's display name and the document kind.
    assert researcher.calls == [(("HDFC Bank", "loan"), {})]

    formats = await _formats(db, "HDFC Bank")
    by_recipe = {tuple(row.recipe): row for row in formats}
    worked = by_recipe[("NAME4_LOWER", "YYYY")]
    assert (worked.status, worked.origin, worked.kind) == ("verified", "research", "loan")
    assert worked.source_url == SOURCE and worked.verified_at and worked.researched_at
    # The recipe that never opened a PDF never becomes verified.
    assert by_recipe[("PAN_UPPER", "DDMM")].status == "candidate"
    [loan] = await loan_t._loans(db)
    assert loan.statement_pattern_id == worked.id
    assert (await _loan_report(db, owner.id)).waiting_on is None
    # The password reached neither the model, the format store nor a log.
    assert not any(secret in prompt for prompt in llm.prompts for secret in SECRETS)
    assert not any(secret in str(row.recipe) + row.label for row in formats for secret in SECRETS)
    assert not any(secret in caplog.text for secret in SECRETS)


async def test_a_known_issuer_is_researched_only_when_every_format_was_built_and_failed(
    db, bell_syncs
):
    owner = await _owner(db)
    await _facts(db, owner.id, mobile=False)  # bajaj_mobile cannot be built: ask first
    await loan_t._arrive(db, owner.id, loan_t._email("las"))
    researcher = FakeResearcher(("NAME4_LOWER", "YYYY"))
    pdf = loan_t._pdf(loan_fx.LAS_TEXT, password=RESEARCHED_PASSWORD)
    llm = loan_t.FakeLLM({loan_fx.LAS_ACCOUNT: loan_fx.LAS_READING})
    result = await loan_report.process_statements(
        db, owner.id, llm=llm, fetcher=loan_t.Fetcher({"att-las": pdf}), researcher=researcher
    )
    assert result.by_status == {"needs_password": 1}
    assert researcher.calls == []
    waiting = (await _loan_report(db, owner.id)).waiting_on
    assert waiting == {"need": "fact", "field": "mobile", "scope": None}

    # With the mobile saved every Bajaj format is built and fails: now it is looked up.
    await set_private(db, owner.id, "mobile", None, MOBILE)
    await db.execute(update(FinanceLoanReport).values(status="pending"))
    await db.commit()
    again = await loan_report.process_statements(
        db, owner.id, llm=llm, fetcher=loan_t.Fetcher({"att-las": pdf}), researcher=researcher
    )
    assert again.by_status == {"ok": 1}
    assert researcher.calls == [(("Bajaj Finserv", "loan"), {})]


# --- AC5: a verified format is shared; research is weekly ---------------------------


async def test_a_verified_format_opens_another_owners_report_without_research(db, bell_syncs):
    first = await _owner(db, "a@example.com")
    await _facts(db, first.id)
    await _home_report(db, first.id)
    pdf = loan_t._pdf(loan_fx.HOME_TEXT, password=RESEARCHED_PASSWORD)
    researcher = FakeResearcher(("NAME4_LOWER", "YYYY"))
    await _run_loans(db, first.id, {"att-h1": pdf}, researcher)
    assert len(researcher.calls) == 1

    second = await _owner(db, "b@example.com")
    await _facts(db, second.id)
    await _home_report(db, second.id, "h2")
    later = FakeResearcher(("PAN_LOWER",))
    result, _ = await _run_loans(db, second.id, {"att-h2": pdf}, later)
    assert result.by_status == {"ok": 1}
    assert later.calls == []
    [verified] = [row for row in await _formats(db, "HDFC Bank") if row.status == "verified"]
    loans = await loan_t._loans(db)
    assert {loan.statement_pattern_id for loan in loans} == {verified.id}
    # One row per recipe however many owners it opened statements for.
    recipes_stored = [tuple(row.recipe) for row in await _formats(db, "HDFC Bank")]
    assert len(recipes_stored) == len(set(recipes_stored))


async def test_a_failing_candidate_is_never_verified_and_the_issuer_waits_a_week(db, bell_syncs):
    owner = await _owner(db)
    await _facts(db, owner.id)
    await _home_report(db, owner.id)
    unguessable = "nothing-builds-this-1"  # pragma: allowlist secret
    pdf = loan_t._pdf(loan_fx.HOME_TEXT, password=unguessable)
    researcher = FakeResearcher(("PAN_LOWER", "YYYY"))
    result, _ = await _run_loans(db, owner.id, {"att-h1": pdf}, researcher)
    assert result.by_status == {"needs_password": 1}
    assert len(researcher.calls) == 1
    [candidate] = await _formats(db, "HDFC Bank")
    assert candidate.status == "candidate" and candidate.verified_at is None

    # Every format built with all its facts and failed: the last resort is the password,
    # listing each format tried (the researched one with its source), facts named only.
    waiting = (await _loan_report(db, owner.id)).waiting_on
    [loan] = await loan_t._loans(db)
    assert waiting["need"] == "password" and waiting["account_id"] == loan.id
    researched = [item for item in waiting["tried"] if item["format_id"] == candidate.id]
    assert researched == [
        {
            "format_id": candidate.id,
            "label": "PAN in small letters + year of birth",
            "source_url": SOURCE,
            "fields_used": ["pan", "date_of_birth"],
        }
    ]
    assert not any(secret in str(waiting) for secret in (*SECRETS, unguessable))

    # A new report within the week: no second lookup, the candidate is tried, still locked.
    await _home_report(db, owner.id, "h2", received=datetime(2026, 11, 20, 6, 0))
    again = FakeResearcher(("NAME4_LOWER", "YYYY"))
    second, _ = await _run_loans(db, owner.id, {"att-h2": pdf}, again)
    assert second.by_status == {"needs_password": 1}
    assert again.calls == []
    assert [row.status for row in await _formats(db, "HDFC Bank")] == ["candidate"]

    # A week later the issuer may be looked up again.
    await db.execute(
        update(StatementFormat).values(
            researched_at=datetime.now(UTC).replace(tzinfo=None)
            - unlock.RESEARCH_COOLDOWN
            - timedelta(hours=1)
        )
    )
    await db.execute(update(FinanceLoanReport).values(status="pending"))
    await db.commit()
    await _run_loans(db, owner.id, {"att-h1": pdf, "att-h2": pdf}, again)
    assert len(again.calls) == 1


async def test_research_that_finds_nothing_or_fails_is_not_repeated_within_the_week(db, bell_syncs):
    owner = await _owner(db)
    await _facts(db, owner.id)
    await _home_report(db, owner.id)
    pdf = loan_t._pdf(loan_fx.HOME_TEXT, password="nothing-builds-this-2")
    broken = BrokenResearcher()
    result, _ = await _run_loans(db, owner.id, {"att-h1": pdf}, broken)
    assert result.by_status == {"needs_password": 1}  # research failing never fails capture
    assert broken.calls == 1
    [marker] = await _formats(db, "HDFC Bank")
    assert (marker.status, marker.recipe, marker.origin) == ("failed", [], "research")

    await db.execute(update(FinanceLoanReport).values(status="pending"))
    await db.commit()
    await _run_loans(db, owner.id, {"att-h1": pdf}, broken)
    assert broken.calls == 1


async def test_research_drops_unknown_overlong_and_password_recipes(db, bell_syncs):
    owner = await _owner(db)
    await _facts(db, owner.id)
    await _home_report(db, owner.id)
    researcher = FakeResearcher(
        ("NOT_A_TOKEN",),
        ("NAME4_UPPER", "DDMM", "YYYY", "PAN_UPPER", "MOBILE"),
        ("STATEMENT_PASSWORD",),
        ("NAME4_LOWER", "YYYY"),
    )
    pdf = loan_t._pdf(loan_fx.HOME_TEXT, password=RESEARCHED_PASSWORD)
    result, _ = await _run_loans(db, owner.id, {"att-h1": pdf}, researcher)
    assert result.by_status == {"ok": 1}
    assert [tuple(row.recipe) for row in await _formats(db, "HDFC Bank")] == [
        ("NAME4_LOWER", "YYYY")
    ]


# --- AC8: the password is asked for last, and only then ------------------------------


async def test_a_missing_fact_is_asked_before_the_password(db, bell_syncs):
    owner = await _owner(db)
    await card_t._arrive(db, owner.id, card_t._email("m1"))
    await _facts(db, owner.id, first_name=None, last_name=None, mobile=False)
    researcher = FakeResearcher(("NAME4_LOWER", "YYYY"))
    result = await card_statements.process_statements(
        db,
        owner.id,
        fetcher=card_t.Fetcher({"att-m1": card_t._hdfc_pdf()}),
        researcher=researcher,
    )
    assert result.by_status == {"needs_password": 1}
    assert researcher.calls == []  # the issuer's own formats are not spent yet
    statement = await card_t._statement(db, owner.id, "m1")
    assert statement.waiting_on == {"need": "fact", "field": "first_name", "scope": None}
    assert bell_syncs == [owner.id]

    # The fact arrives (the bell's answer saves it and requeues): it opens, nothing waits.
    await set_private(db, owner.id, "first_name", None, card_fx.FAKE_FIRST)
    await db.execute(update(FinanceCardStatement).values(status="pending"))
    await db.commit()
    done = await card_statements.process_statements(
        db,
        owner.id,
        fetcher=card_t.Fetcher({"att-m1": card_t._hdfc_pdf()}),
        researcher=researcher,
    )
    assert done.by_status == {"ok": 1}
    assert (await card_t._statement(db, owner.id, "m1")).waiting_on is None


async def test_a_card_statement_asks_for_the_password_only_when_every_format_fails(db, bell_syncs):
    owner = await _owner(db)
    await _facts(db, owner.id)
    await card_t._arrive(db, owner.id, card_t._email("m1"))
    researcher = FakeResearcher(("PAN_LOWER", "DDMM"))
    pdf = card_t._hdfc_pdf(password="nobody-guesses-this")
    result = await card_statements.process_statements(
        db, owner.id, fetcher=card_t.Fetcher({"att-m1": pdf}), researcher=researcher
    )
    assert result.by_status == {"needs_password": 1}
    assert researcher.calls == [(("HDFC Bank", "card"), {})]
    card = await card_t._card(db)
    waiting = (await card_t._statement(db, owner.id, "m1")).waiting_on
    assert waiting["need"] == "password" and waiting["account_id"] == card.id
    assert [item["format_id"] for item in waiting["tried"]][:5] == [
        "hdfc_name4_ddmm_upper",
        "hdfc_name4_card4_upper",
        "hdfc_card4_ddmm",
        "hdfc_dob_ddmmyyyy",
        "hdfc_pan_upper",
    ]
    assert waiting["tried"][-1]["source_url"] == SOURCE
    [question] = await card_statements.questions(db, owner.id)
    assert question.account_id == card.id


async def test_a_locked_cas_waits_on_its_scope_password(db, bell_syncs):
    owner = await _owner(db)
    await set_private(db, owner.id, "pan", None, cas_fx.PAN)
    await db.commit()
    await cas_t._arrive(db, owner.id, cas_t._email("cams1", dkim="camsonline.com"))
    result = await cas_import.process_statements(
        db,
        owner.id,
        fetcher=cas_t.Fetcher({"att-cams1": cas_fx.make_pdf(cas_fx.CAMS_CAS, password="own-1")}),
        researcher=FakeResearcher(),
    )
    assert result.by_status == {"needs_password": 1}
    statement = (await db.execute(select(FinanceCasStatement))).scalar_one()
    await db.refresh(statement)
    assert statement.waiting_on["need"] == "password"
    assert statement.waiting_on["cas_scope"] == "cas:rta"
    assert [item["format_id"] for item in statement.waiting_on["tried"]] == [
        "cas_pan_upper",
        "cas_pan_lower",
    ]
    # The empty research run is kept so CAMS is not looked up again this week.
    assert [(row.issuer, row.status) for row in await _formats(db)] == [("CAMS", "failed")]


# --- Pure pieces ------------------------------------------------------------------------


def test_order_puts_the_issuer_first_the_fallback_after_and_dedupes_by_recipe():
    stored = [
        StatementFormat(
            id="row-cand",
            issuer="X",
            kind="loan",
            recipe=["PAN_LOWER"],
            label="l",
            origin="research",
            status="candidate",
        ),
        StatementFormat(
            id="row-learned",
            issuer="X",
            kind="loan",
            recipe=["NAME4_LOWER", "YYYY"],
            label="l",
            origin="learned",
            status="verified",
        ),
    ]
    ordered, own = unlock.order_formats(
        issuer_seed=recipes.LENDER_SEED["axis"],
        stored=stored,
        fallback_seed=recipes.FALLBACK_SEED,
        remembered="row-learned",
    )
    ids = [item.id for item in ordered]
    assert ids[:3] == ["row-learned", "axis_loan_name4_ddmm_upper", "loan_dob_ddmmyyyy"]
    # PAN_LOWER is already the fallback's loan_pan_lower: the candidate row is a duplicate.
    assert "row-cand" not in ids and "loan_pan_lower" in ids
    # The axis name4+DDMM recipe equals the fallback's upper one: kept once, as the issuer's.
    assert "loan_name4_ddmm_upper" not in ids
    assert own == {"axis_loan_name4_ddmm_upper", "row-learned"}


async def test_upsert_never_duplicates_and_only_raises_a_status(db):
    first = await unlock.upsert_format(
        db, issuer="Q", kind="card", tokens=("PAN_UPPER",), origin="research", status="candidate"
    )
    again = await unlock.upsert_format(
        db, issuer="Q", kind="card", tokens=("PAN_UPPER",), origin="learned", status="verified"
    )
    back = await unlock.upsert_format(
        db, issuer="Q", kind="card", tokens=("PAN_UPPER",), origin="research", status="candidate"
    )
    assert first.id == again.id == back.id
    assert back.status == "verified"
    other_kind = await unlock.upsert_format(
        db, issuer="Q", kind="loan", tokens=("PAN_UPPER",), origin="research", status="candidate"
    )
    assert other_kind.id != first.id
    assert len(await _formats(db, "Q")) == 2
