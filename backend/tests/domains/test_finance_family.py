"""Family money: neither spending nor income, learned per payee on both sides.

A ``family`` row is never Spent or Came in; the month reports what was sent and
what was received apart. The row stores its side (``flow``) because the type
does not say it: becoming family keeps the side of the type it had. A family
payee rule retypes that payee's expenses, income and transfers either way, never
a refund or an investment, and never a row the owner edited. The email fixtures
are SYNTHETIC (fake names, digits and references).
"""

from dataclasses import replace
from datetime import date, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.domains.finance import service
from app.domains.finance.capture import own_money, pipeline, processor
from app.domains.finance.models import FAMILY, FinanceTransaction
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _own, _rows, _store
from tests.domains.test_finance_own_money import (  # noqa: F401  (the owner fixture)
    OWNER,
    SELF_UNPAIRED_DEBIT,
    _accounts,
    _hdfc,
    owner,
)

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


async def _auth(client, email: str) -> dict:
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "Family"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture
async def headers(client):
    return await _auth(client, "family-money@example.com")


async def _row(client, headers, **payload):
    body = {"amount_minor": 100_000, "occurred_on": "2026-11-10"}
    body.update(payload)
    response = await client.post("/api/finance/transactions", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def _patch(client, headers, row_id, **body):
    response = await client.patch(f"/api/finance/transactions/{row_id}", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def _get(client, headers, row_id):
    return (await client.get(f"/api/finance/transactions/{row_id}", headers=headers)).json()


async def _month(client, headers):
    response = await client.get("/api/finance/month?month=2026-11", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- Totals -------------------------------------------------------------------


async def test_family_money_is_never_spent_or_came_in_and_both_sides_are_reported(client, headers):
    await _row(client, headers, amount_minor=100_000)  # expense
    await _row(client, headers, amount_minor=500_000, direction="income")
    await _row(client, headers, amount_minor=40_000, direction="transfer")
    await _row(client, headers, amount_minor=200_000, direction="family")  # sent by default
    await _row(client, headers, amount_minor=70_000, direction="family", flow="in")
    await _row(client, headers, amount_minor=30_000, direction="family", status="needs_review")

    month = await _month(client, headers)
    assert month["spent_minor"] == 100_000
    assert month["income_minor"] == 500_000
    assert month["moved_minor"] == 40_000
    assert month["family_sent_minor"] == 200_000
    assert month["family_received_minor"] == 70_000
    # An unanswered family row counts only in "waiting on you".
    assert month["needs_review_count"] == 1
    assert month["needs_review_minor"] == 30_000
    assert month["by_head"] == [] or all(h["spent_minor"] == 100_000 for h in month["by_head"])

    overview = (await client.get("/api/finance/overview", headers=headers)).json()
    assert overview["month"]["total_minor"] in (0, 100_000)  # the clock's month; never family


async def test_family_rows_are_whole_amounts_and_never_split(client, headers):
    row = await _row(client, headers, amount_minor=90_000, my_share_minor=30_000)
    assert row["my_share_minor"] == 30_000
    family = await _patch(client, headers, row["id"], direction="family")
    assert family["my_share_minor"] == 90_000


async def test_the_list_filters_family_alone_and_in_comma_lists(client, headers):
    sent = await _row(client, headers, direction="family", counterparty="Amma")
    received = await _row(client, headers, direction="family", flow="in", counterparty="Amma")
    spent = await _row(client, headers, merchant="Zomato")
    await _row(client, headers, direction="income")

    response = await client.get(
        "/api/finance/transactions?month=2026-11&direction=family", headers=headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert {row["id"] for row in body["transactions"]} == {sent["id"], received["id"]}
    assert {row["flow"] for row in body["transactions"]} == {"out", "in"}
    assert body["total_minor"] == 0  # family is never net spend

    both = (
        await client.get(
            "/api/finance/transactions?month=2026-11&direction=family,expense", headers=headers
        )
    ).json()
    assert {row["id"] for row in both["transactions"]} == {sent["id"], received["id"], spent["id"]}
    assert both["total_minor"] == 100_000

    bad = await client.get("/api/finance/transactions?direction=family,cousins", headers=headers)
    assert bad.status_code == 400


# --- Marking a row ----------------------------------------------------------------


async def test_becoming_family_keeps_the_side_of_the_type_it_had(client, headers):
    paid = await _row(client, headers, counterparty="Amma")
    came_in = await _row(client, headers, direction="income", counterparty="Anna")

    sent = await _patch(client, headers, paid["id"], direction="family")
    received = await _patch(client, headers, came_in["id"], direction="family")
    assert (sent["direction"], sent["flow"], sent["user_edited"]) == ("family", "out", True)
    assert (received["direction"], received["flow"]) == ("family", "in")

    # Re-sending family keeps the side; an explicit flow is the owner's word.
    assert (await _patch(client, headers, sent["id"], direction="family"))["flow"] == "out"
    assert (await _patch(client, headers, sent["id"], flow="in"))["flow"] == "in"
    # Leaving family drops the side.
    back = await _patch(client, headers, received["id"], direction="income")
    assert back["flow"] is None


async def test_a_flow_on_another_type_is_ignored(client, headers):
    row = await _row(client, headers, direction="expense", flow="in")
    assert row["flow"] is None
    assert (await _patch(client, headers, row["id"], flow="in"))["flow"] is None


# --- Learning per payee -----------------------------------------------------------


async def _teach(client, headers, row_id, **body):
    response = await client.post(
        f"/api/finance/transactions/{row_id}/rule", headers=headers, json=body or None
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_family_rule_retypes_the_payee_both_ways_but_never_a_refund(client, headers):
    source = await _row(client, headers, counterparty="Lakshmi Rampalli")
    paid = await _row(client, headers, counterparty="LAKSHMI RAMPALLI", occurred_on="2026-10-02")
    came_in = await _row(
        client, headers, counterparty="Lakshmi Rampalli", direction="income", amount_minor=7_000
    )
    refund = await _row(client, headers, merchant="Lakshmi Rampalli", direction="refund")
    invested = await _row(client, headers, counterparty="Lakshmi Rampalli", direction="investment")
    edited = await _row(client, headers, counterparty="Lakshmi Rampalli", title="Rent share")
    await _patch(client, headers, edited["id"], title="My rent share")  # the owner's row
    stranger = await _row(client, headers, counterparty="Zomato")

    await _patch(client, headers, source["id"], direction="family")
    taught = await _teach(client, headers, source["id"], fields=["direction"])
    assert taught["rule"]["direction"] == "family"
    assert taught["applied_count"] == 2

    assert (await _get(client, headers, paid["id"]))["direction"] == "family"
    assert (await _get(client, headers, paid["id"]))["flow"] == "out"
    assert (await _get(client, headers, paid["id"]))["user_edited"] is False
    assert (await _get(client, headers, came_in["id"]))["flow"] == "in"
    assert (await _get(client, headers, refund["id"]))["direction"] == "refund"
    assert (await _get(client, headers, invested["id"]))["direction"] == "investment"
    assert (await _get(client, headers, edited["id"]))["direction"] == "expense"
    assert (await _get(client, headers, stranger["id"]))["direction"] == "expense"

    month = await _month(client, headers)
    assert month["family_received_minor"] == 7_000
    assert month["income_minor"] == 0

    undone = await client.post(f"/api/finance/rules/undo/{taught['undo_token']}", headers=headers)
    assert undone.status_code == 204
    restored = await _get(client, headers, paid["id"])
    assert (restored["direction"], restored["flow"]) == ("expense", None)
    restored = await _get(client, headers, came_in["id"])
    assert (restored["direction"], restored["flow"]) == ("income", None)
    rules = (await client.get("/api/finance/rules", headers=headers)).json()
    assert rules == []


async def test_a_spending_rule_never_crosses_a_family_rows_side(client, headers):
    sent = await _row(client, headers, counterparty="Anna", direction="family")
    received = await _row(client, headers, counterparty="Anna", direction="family", flow="in")
    source = await _row(client, headers, counterparty="Anna")

    taught = await _teach(client, headers, source["id"], fields=["direction"])
    assert taught["applied_count"] == 1
    now_spent = await _get(client, headers, sent["id"])
    assert (now_spent["direction"], now_spent["flow"]) == ("expense", None)
    assert (await _get(client, headers, received["id"]))["direction"] == "family"


async def test_a_transfer_becoming_family_takes_its_side_from_the_type_it_had(db, sample_user):
    row = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 5_000, "direction": "transfer"}
    )
    updated = await service.update_transaction(db, sample_user.id, row, {"direction": FAMILY})
    assert updated.flow == "out"  # no evidence: taken as sent


# --- One-tap answers ----------------------------------------------------------------


def test_person_payee_options_offer_spending_family_or_moved_on_either_side():
    debit = service.person_payee_review_options("debit")
    credit = service.person_payee_review_options("credit", current="transfer")
    assert [o["patch"]["direction"] for o in debit] == ["expense", "family", "transfer"]
    assert [o["label"] for o in credit] == ["Moved from my account", "Came in", "Family"]
    for option in (*debit, *credit):
        assert set(option["patch"]) <= service.REVIEW_PATCH_FIELDS


async def test_a_family_answer_posts_the_row_on_its_side(client, headers):
    for side, direction, flow in (("debit", "expense", "out"), ("credit", "income", "in")):
        options = service.person_payee_review_options(side, current=direction)
        row = await _row(
            client,
            headers,
            direction=direction,
            counterparty="Anna",
            status="needs_review",
            review_question="₹1,000 to Anna — spending, family or money moved?",
            review_options=options,
        )
        family = next(o for o in row["review_options"] if o["patch"]["direction"] == "family")
        answered = await _patch(client, headers, row["id"], **family["patch"], status="posted")
        assert (answered["direction"], answered["flow"], answered["status"]) == (
            "family",
            flow,
            "posted",
        )


# --- Capture: later mail from a family payee ------------------------------------------

MOTHER_DEBIT = _hdfc(
    "hdfc-imps-mother",
    "Debit alert: IMPS to Lakshmi Rampalli",
    "Dear Customer, Rs.10,000.00 has been debited from account **9556 towards IMPS to "
    "LAKSHMI RAMPALLI on 11-11-26.",
    datetime(2026, 11, 11, 5, 0),
    kind="bank_alert",
    amount="Rs.10,000.00",
    counterparty="LAKSHMI RAMPALLI",
    occurred_on="2026-11-11",
    title="IMPS to Lakshmi Rampalli",
)

MOTHER_CREDIT = _hdfc(
    "hdfc-imps-from-mother",
    "Credit alert: IMPS from Lakshmi Rampalli",
    "Dear Customer, Rs.3,000.00 has been credited to your account **9556 on 12-11-26 by "
    "IMPS from LAKSHMI RAMPALLI.",
    datetime(2026, 11, 12, 5, 0),
    kind="bank_alert",
    direction="credit",
    transaction_type="income",
    amount="Rs.3,000.00",
    counterparty="LAKSHMI RAMPALLI",
    occurred_on="2026-11-12",
    title="IMPS from Lakshmi Rampalli",
)

FAMILY_EMAILS = (MOTHER_DEBIT, MOTHER_CREDIT, SELF_UNPAIRED_DEBIT, corpus.KOTAK_REFUND)


async def _pass(db, user_id, *emails):
    await _store(db, user_id, *emails)
    return await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(FAMILY_EMAILS))


async def test_a_family_rule_books_later_mail_as_family_both_ways(db, owner):  # noqa: F811
    await _accounts(db, owner.id)
    await service.create_payee_rule(
        db, owner.id, {"match_key": "Lakshmi Rampalli", "direction": FAMILY}
    )
    await db.commit()
    await _pass(db, owner.id, MOTHER_DEBIT, MOTHER_CREDIT)

    rows = {row.amount_minor: row for row in await _rows(db, owner.id)}
    assert (rows[1_000_000].direction, rows[1_000_000].flow) == (FAMILY, "out")
    assert (rows[300_000].direction, rows[300_000].flow) == (FAMILY, "in")
    assert all(row.status == "posted" and not row.user_edited for row in rows.values())
    month = await service.month_cash_flow(db, owner.id, month="2026-11")
    assert (month.spent_minor, month.income_minor) == (0, 0)
    assert (month.family_sent_minor, month.family_received_minor) == (1_000_000, 300_000)


async def test_a_second_alert_of_family_money_merges_into_the_family_row(db, owner):  # noqa: F811
    await _accounts(db, owner.id)
    await service.create_payee_rule(
        db, owner.id, {"match_key": "Lakshmi Rampalli", "direction": FAMILY}
    )
    await db.commit()
    await _pass(db, owner.id, MOTHER_DEBIT)
    repeat = replace(
        MOTHER_DEBIT,
        id="hdfc-imps-mother-repeat",
        subject="IMPS debit: Lakshmi Rampalli",
        received=datetime(2026, 11, 11, 5, 5),
    )
    await _store(db, owner.id, repeat)
    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM((repeat,)))
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.flow) == (FAMILY, "out")


async def test_a_family_rule_wins_over_the_self_name_rule(db, owner):  # noqa: F811
    await _accounts(db, owner.id)
    await service.create_payee_rule(db, owner.id, {"match_key": "AASISH R", "direction": FAMILY})
    await db.commit()
    await _pass(db, owner.id, SELF_UNPAIRED_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.flow, row.status) == (FAMILY, "out", "posted")
    assert row.counter_account_id is None


async def test_a_family_rule_never_turns_a_merchant_refund_into_family(db, sample_user):
    await _own(db, sample_user.id, corpus.KOTAK_REFUND)
    await service.create_payee_rule(
        db, sample_user.id, {"match_key": "MYNTRA DESIGNS", "direction": FAMILY}
    )
    await db.commit()
    await _pass(db, sample_user.id, corpus.KOTAK_REFUND)
    (row,) = await _rows(db, sample_user.id)
    assert row.direction == "refund" and row.flow is None


async def test_a_relative_who_shares_the_surname_is_never_a_self_transfer(db, owner):  # noqa: F811
    assert own_money.is_own_name("LAKSHMI RAMPALLI", OWNER) is False
    await _accounts(db, owner.id)
    await _pass(db, owner.id, MOTHER_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense"  # the model's type; no own-money rule fired


async def test_the_own_money_backfill_never_retypes_a_family_row(db, owner):  # noqa: F811
    await _accounts(db, owner.id)
    await _pass(db, owner.id, SELF_UNPAIRED_DEBIT)
    (row,) = await _rows(db, owner.id)
    # The owner says "AASISH R" is a cousin, not them.
    await service.update_transaction(db, owner.id, row, {"direction": FAMILY, "status": "posted"})
    await db.commit()
    assert await own_money.reclassify_existing(db, owner.id) == 0
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.flow) == (FAMILY, "out")


async def test_a_staged_transfer_credit_becomes_family_received(db, owner):  # noqa: F811
    await _accounts(db, owner.id)
    credit = _hdfc(
        "hdfc-imps-from-aasish-r",
        "Credit alert: IMPS from AASISH R",
        "Dear Customer, Rs.4,000.00 has been credited to your account **9556 on 12-11-26 by "
        "IMPS from AASISH R.",
        datetime(2026, 11, 12, 6, 0),
        kind="bank_alert",
        direction="credit",
        transaction_type="income",
        amount="Rs.4,000.00",
        counterparty="AASISH R",
        occurred_on="2026-11-12",
        title="IMPS from Aasish R",
    )
    await _store(db, owner.id, credit)
    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM((credit,)))
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer"  # the self-name rule asks "moved from your own account?"
    answered = await service.update_transaction(
        db, owner.id, row, {"direction": FAMILY, "status": "posted"}
    )
    assert answered.flow == "in"  # the email proved a credit


UNSIDED = _hdfc(
    "hdfc-imps-unsided",
    "IMPS alert: Lakshmi Rampalli",
    "Dear Customer, IMPS of Rs.2,000.00 on account **9556 with LAKSHMI RAMPALLI on 13-11-26.",
    datetime(2026, 11, 13, 5, 0),
    kind="bank_alert",
    direction=None,
    amount="Rs.2,000.00",
    counterparty="LAKSHMI RAMPALLI",
    occurred_on="2026-11-13",
    title="IMPS Lakshmi Rampalli",
)


async def test_family_mail_with_no_proven_side_asks_which_way_it_went(db, owner):  # noqa: F811
    await _accounts(db, owner.id)
    await service.create_payee_rule(
        db, owner.id, {"match_key": "Lakshmi Rampalli", "direction": FAMILY}
    )
    await db.commit()
    await _store(db, owner.id, UNSIDED)
    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM((UNSIDED,)))
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.status) == (FAMILY, "needs_review")
    assert "LAKSHMI RAMPALLI" in row.review_question and "₹2,000" in row.review_question
    # Every answer keeps it family: the question is only which way it went.
    patches = [option["patch"] for option in row.review_options]
    assert patches[:2] == [
        {"direction": FAMILY, "flow": "out"},
        {"direction": FAMILY, "flow": "in"},
    ]
    month = await service.month_cash_flow(db, owner.id, month="2026-11")
    assert (month.spent_minor, month.family_sent_minor, month.needs_review_minor) == (
        0,
        0,
        200_000,
    )

    received = row.review_options[1]
    answered = await service.update_transaction(
        db, owner.id, row, {**received["patch"], "status": "posted"}
    )
    assert (answered.direction, answered.flow, answered.status) == (FAMILY, "in", "posted")


async def test_a_review_answer_may_set_flow_only_for_family(client, headers):
    bad = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={
            "amount_minor": 1_000,
            "status": "needs_review",
            "review_question": "?",
            "review_options": [{"label": "In", "patch": {"direction": "income", "flow": "in"}}],
        },
    )
    assert bad.status_code == 400
    sideways = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={
            "amount_minor": 1_000,
            "status": "needs_review",
            "review_options": [{"label": "?", "patch": {"direction": "family", "flow": "up"}}],
        },
    )
    assert sideways.status_code in (400, 422)


async def test_an_older_rule_undo_never_leaves_a_side_on_another_type(client, headers, db):
    row = await _row(client, headers, counterparty="Anna", direction="family")
    first = await _teach(
        client,
        headers,
        (await _row(client, headers, counterparty="Anna"))["id"],
        fields=["direction"],
    )
    assert (await _get(client, headers, row["id"]))["direction"] == "expense"
    second = await _row(client, headers, counterparty="Anna", direction="transfer")
    await _teach(client, headers, second["id"], fields=["direction"])
    assert (await _get(client, headers, row["id"]))["direction"] == "transfer"

    undone = await client.post(f"/api/finance/rules/undo/{first['undo_token']}", headers=headers)
    assert undone.status_code == 204
    stored = (
        await db.execute(
            text("SELECT direction, flow FROM finance_transactions WHERE id = :id"),
            {"id": row["id"]},
        )
    ).one()
    # The newer rule's type stands, and a side never outlives family.
    assert tuple(stored) == ("transfer", None)


async def test_the_database_keeps_flow_and_family_together(db, sample_user):
    row = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 5_000, "direction": FAMILY}
    )
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text("UPDATE finance_transactions SET flow = NULL WHERE id = :id"), {"id": row.id}
            )
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(
                text("UPDATE finance_transactions SET direction = 'expense' WHERE id = :id"),
                {"id": row.id},
            )


async def test_duplicate_matching_puts_a_family_row_on_its_own_side(db, sample_user):
    sent = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 5_000, "direction": FAMILY}
    )
    received = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 5_000, "direction": FAMILY, "flow": "in"}
    )
    income = await service.create_transaction(
        db, sample_user.id, {"amount_minor": 5_000, "direction": "income"}
    )

    async def matching(direction, flow=None):
        result = await db.execute(
            select(FinanceTransaction.id).where(
                FinanceTransaction.user_id == sample_user.id,
                pipeline._same_flow_rows(direction, flow),
            )
        )
        return set(result.scalars())

    assert await matching(FAMILY, "in") == {received.id, income.id}
    assert await matching(FAMILY, "out") == {sent.id}
    assert await matching("income") == {received.id, income.id}
    assert await matching("expense") == {sent.id}


# --- The Assistant --------------------------------------------------------------------


async def test_the_assistant_logs_and_corrects_family_money_with_undo(db, sample_user):
    registry = build_default_registry()
    context = CapabilityContext(db=db, user_id=sample_user.id, today=date(2026, 11, 14))
    log = registry.get("finance.log_expense")
    logged = await log.run(
        context,
        log.input_schema.model_validate(
            {"amount": 5000, "merchant": "Amma", "direction": "family", "flow": "in"}
        ),
    )
    assert "received from family" in logged.output["summary"]
    row = await service.get_transaction(db, sample_user.id, logged.output["expense_id"])
    assert (row.direction, row.flow) == (FAMILY, "in")

    update = registry.get("finance.update_expense")
    changed = await update.run(
        context,
        update.input_schema.model_validate({"expense_id": row.id, "direction": "expense"}),
    )
    await db.refresh(row)
    assert (row.direction, row.flow) == ("expense", None)
    undo = registry.get(changed.undo.capability)
    await undo.run(context, undo.input_schema.model_validate(changed.undo.params))
    await db.refresh(row)
    assert (row.direction, row.flow) == (FAMILY, "in")

    listing = registry.get("finance.list_transactions")
    listed = await listing.run(
        context, listing.input_schema.model_validate({"direction": "family"})
    )
    assert [r["id"] for r in listed.output["transactions"]] == [row.id]

    summary = registry.get("finance.summary")
    read = await summary.run(context, summary.input_schema.model_validate({}))
    assert read.output["cash_flow"]["family_received_minor"] == 500_000
    assert read.output["family_label"] == "₹0 sent · ₹5,000 received"


def test_a_person_payee_is_offered_family_and_a_shop_is_not():
    from app.domains.finance.capture import pipeline

    def directions(payee, direction="expense"):
        _question, options = pipeline.review_prompt(
            "low_confidence", amount_minor=50_000, payee=payee, direction=direction, day=None
        )
        return {option["patch"].get("direction") for option in options}

    for person in ("NOLLI MURTHY", "srikanth8071@okicici (ANUGANDULA SRIKANTH)"):
        assert FAMILY in directions(person), person
    assert FAMILY in directions("V KAMESWARA RAO S UMA DEVI RAMPALLI", direction="income")
    for shop in (
        "RAMU TEA",
        "Amazon",
        "Larsen and Toubro Finance LTF",
        "Sri Sita Rama Fuels",
        "swiggy@icici",
        "Medchal toll plaza",
    ):
        assert FAMILY not in directions(shop), shop
