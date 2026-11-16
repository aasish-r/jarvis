"""Email evidence → ledger, end to end at the highest seam (#354).

Each case stores a Gmail message exactly as the sync does (``evidence.store_email``),
runs the extraction pass with the model stubbed by a recorded answer
(``finance_email_corpus.RecordedLLM``), and asserts what the ledger shows:
posted, staged with a question, merged, a receipt kept, evidence only, or
ignored. The adversarial cases pin the trust boundary: nothing books that code
verification does not prove.
"""

import json
import logging
from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.core import scheduler as scheduler_module
from app.core.models import LLMCall
from app.domains.audit.models import AiAuditLog
from app.domains.finance import service as finance_service
from app.domains.finance.capture import evidence, gmail_client, gmail_service, processor
from app.domains.finance.capture.crypto import decrypt_body, encrypt_secret
from app.domains.finance.capture.extraction import PROMPT_VERSION
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from tests.domains import finance_email_corpus as corpus

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


async def _store(db, user_id, *emails):
    for email in emails:
        await evidence.store_email(
            db,
            user_id,
            gmail_client.FetchedEmail(
                message_id=email.id,
                sender=email.sender,
                subject=email.subject,
                received_at=email.received,
                body_text=email.body,
                dkim_domain=email.dkim,
            ),
        )
    await db.commit()


async def _run(db, user_id, *emails, llm=None):
    await _store(db, user_id, *emails)
    return await processor.process_pending(db, user_id, llm=llm or corpus.RecordedLLM())


async def _record(db, user_id, email_id) -> FinanceSourceRecord:
    return (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.external_message_id == email_id,
            )
        )
    ).scalar_one()


async def _rows(db, user_id, *, status=None) -> list[FinanceTransaction]:
    statement = select(FinanceTransaction).where(
        FinanceTransaction.user_id == user_id, FinanceTransaction.deleted_at.is_(None)
    )
    if status:
        statement = statement.where(FinanceTransaction.status == status)
    return list((await db.execute(statement.order_by(FinanceTransaction.created_at))).scalars())


async def _head_name(db, user_id, head_id):
    if head_id is None:
        return None
    head = await finance_service.get_head(db, user_id, head_id)
    return head.name


# --- Every single email lands where verification says -------------------------


@pytest.mark.parametrize("email", corpus.SINGLE_EMAILS, ids=lambda email: email.id)
async def test_each_email_lands_where_verification_says(db, sample_user, email):
    user_id = sample_user.id
    report = await _run(db, user_id, email)

    expected = email.expect["status"]
    assert report.failed == 0
    assert report.by_status == {expected: 1}
    record = await _record(db, user_id, email.id)
    assert record.kind == email.llm["kind"]
    assert record.parse_state == ("ignored" if expected == "ignored" else "extracted")
    assert record.parser_version == PROMPT_VERSION
    assert record.extraction_model == "recorded/extraction"
    assert record.summary and record.parsed_at is not None
    stored = json.loads(decrypt_body(record.extraction_encrypted))
    assert stored["extraction"]["kind"] == email.llm["kind"]
    assert stored["outcome"] == expected
    assert email.body.encode() not in record.extraction_encrypted

    rows = await _rows(db, user_id)
    if expected in ("evidence", "ignored", "receipt"):
        # Never a ledger row — not even one waiting for review.
        assert rows == []
        assert (await db.execute(select(func.count(FinanceCaptureCandidate.id)))).scalar_one() == 0
        return

    assert len(rows) == 1
    row = rows[0]
    assert row.source == "gmail" and row.external_ref == email.id
    assert row.amount_minor > 0
    assert row.title  # every booked or staged row arrives titled
    if expected == "posted":
        assert row.status == "posted"
        assert row.review_question is None
        assert row.direction == email.expect.get("direction", "expense")
        assert list(row.tags or []) == email.llm.get("tags", [])
        if "head" in email.expect:
            assert await _head_name(db, user_id, row.head_id) == email.expect["head"]
        if "account" in email.expect:
            account = await finance_service.get_account(db, user_id, row.account_id)
            assert (account.name, account.last4) == email.expect["account"]
            assert account.discovered and "••" not in account.name
    else:
        assert row.status == "needs_review"
        assert row.review_question
        total, _ = await finance_service.month_spend(db, user_id, row.occurred_on)
        assert total == 0  # a staged row counts nowhere until answered
    if "balance" in email.expect:
        account = await finance_service.get_account(db, user_id, row.account_id)
        assert account.balance_minor == email.expect["balance"]
        assert account.balance_as_of == email.received


async def test_titles_heads_and_tags_populate_posted_rows(db, sample_user):
    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL)
    (row,) = await _rows(db, sample_user.id)
    assert row.title == "Fuel at Sri Sita Rama Fuels"
    assert await _head_name(db, sample_user.id, row.head_id) == "Fuel"
    assert row.tags == ["car"]
    assert row.merchant == "SRI SITA RAMA FUELS"
    assert row.counterparty == "SRI SITA RAMA FUELS"


async def test_an_unknown_head_name_never_creates_a_head(db, sample_user):
    await _run(db, sample_user.id, corpus.UNKNOWN_HEAD)
    (row,) = await _rows(db, sample_user.id)
    # "Petrol & Diesel" is not the owner's: the keyword fallback says Fuel.
    assert await _head_name(db, sample_user.id, row.head_id) == "Fuel"
    assert row.place == "Kakinada"
    names = [head.name for head in await finance_service.list_heads(db, sample_user.id)]
    assert "Petrol & Diesel" not in names

    nothing_matches = corpus.Email(
        **{
            **corpus.AXIS_UPI_ZEPTO.__dict__,
            "id": "unmatched-head",
            "body": corpus.AXIS_UPI_ZEPTO.body.replace("ZEPTO MARKETPLACE PRIV", "KUMAR STORES"),
            "llm": {
                **corpus.AXIS_UPI_ZEPTO.llm,
                "head": "Kirana",
                "merchant": "Kumar Stores",
                "counterparty": "KUMAR STORES",
            },
        }
    )
    await _run(db, sample_user.id, nothing_matches, llm=corpus.RecordedLLM([nothing_matches]))
    row = next(r for r in await _rows(db, sample_user.id) if r.external_ref == "unmatched-head")
    assert row.head_id is None
    names = [head.name for head in await finance_service.list_heads(db, sample_user.id)]
    assert "Kirana" not in names


# --- Adversarial --------------------------------------------------------------


async def test_nothing_books_that_verification_does_not_prove(db, sample_user):
    adversarial = (
        corpus.SPOOFED_NO_DKIM,
        corpus.ESP_DKIM_NOT_ALIGNED,
        corpus.LOOKALIKE_DOMAIN,
        corpus.AMOUNT_NOT_IN_BODY,
        corpus.PROMPT_INJECTION,
        corpus.INJECTION_IN_BANK_MAIL,
        corpus.HDFC_OTP,
        corpus.HDFC_PROMO,
        corpus.DECLINED,
        corpus.CAS_STATEMENT,
        corpus.SWIGGY_RECEIPT,
    )
    report = await _run(db, sample_user.id, *adversarial)
    assert report.processed == len(adversarial)
    assert await _rows(db, sample_user.id) == []
    # No account is discovered from an unproven email either.
    assert (await db.execute(select(func.count(FinanceAccount.id)))).scalar_one() == 0
    spoofed = await _record(db, sample_user.id, corpus.SPOOFED_NO_DKIM.id)
    assert spoofed.parse_note == "Evidence only: the sender is not a verified bank."
    assert "sender not verified" in spoofed.summary
    misread = await _record(db, sample_user.id, corpus.AMOUNT_NOT_IN_BODY.id)
    assert misread.parse_note == "Evidence only: the amount is not stated in the email."
    assert "9,999" not in misread.summary


async def test_the_model_is_told_the_email_is_untrusted_data(db, sample_user):
    llm = corpus.RecordedLLM()
    await _run(db, sample_user.id, corpus.PROMPT_INJECTION, llm=llm)
    ((system, prompt),) = llm.prompts
    assert "UNTRUSTED DATA" in system
    head, _, rest = prompt.partition("<email>")
    assert "ignore previous instructions" not in head
    assert "ignore previous instructions" in rest.partition("</email>")[0]
    assert "Owner's Heads: Fuel" in head


async def test_a_promo_that_says_spent_only_ever_stages(db, sample_user):
    await _run(db, sample_user.id, corpus.HDFC_PROMO_SAYS_SPENT)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review"
    assert row.review_question == "Did you spend ₹12,000? It came in a promotional email."


# --- Review questions ---------------------------------------------------------


async def test_a_low_confidence_row_asks_the_models_question_with_allowed_answers(db, sample_user):
    await _run(db, sample_user.id, corpus.HDFC_NEFT_LOW_CONFIDENCE)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review"
    assert row.review_question == "Is ₹25,000 to Rajesh Kumar yours?"
    # The option trying to change the amount is dropped; the allowed ones stay.
    assert row.review_options == [
        {"label": "Paid someone", "patch": {"direction": "expense"}},
        {"label": "Moved to my other bank", "patch": {"direction": "transfer"}},
    ]
    assert row.counterparty == "RAJESH KUMAR"


async def test_a_staged_row_without_a_model_question_gets_a_deterministic_one(db, sample_user):
    await _run(db, sample_user.id, corpus.NO_ACCOUNT_DIGITS)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review" and row.account_id is None
    assert row.review_question == "Is ₹640 to Rapido yours?"
    assert row.review_options == [{"label": "Yes, it's mine", "patch": {}}]


async def test_answering_a_staged_row_posts_it(db, client):
    registered = await client.post(
        "/api/auth/register",
        json={"email": "answer@example.com", "password": PASSWORD, "name": "Money"},
    )
    body = registered.json()
    headers = {"Authorization": f"Bearer {body['token']}"}
    user_id = body["user"]["id"]
    await _run(db, user_id, corpus.HDFC_NEFT_LOW_CONFIDENCE)
    (row,) = await _rows(db, user_id)
    patch = {**row.review_options[1]["patch"], "status": "posted"}
    response = await client.patch(
        f"/api/finance/transactions/{row.id}", json=patch, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["direction"] == "transfer"
    assert response.json()["status"] == "posted"


# --- Dedupe, accounts and balances --------------------------------------------


async def test_duplicate_alerts_merge_into_one_row(db, sample_user):
    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL)
    report = await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL_REPEAT)
    assert report.by_status == {"merged": 1}
    (row,) = await _rows(db, sample_user.id)
    evidence_rows = await finance_service.transaction_evidence(db, sample_user.id, row)
    assert [item.kind for item in evidence_rows] == ["card_alert", "card_alert"]
    assert evidence_rows[0].summary == "HDFC Bank card alert · ₹3,883 · SRI SITA RAMA FUELS"
    (serialized,) = await finance_service.serialize_transactions(db, sample_user.id, [row])
    assert serialized.evidence_count == 2


async def test_accounts_are_discovered_once_per_institution_and_last4(db, sample_user):
    await _run(
        db,
        sample_user.id,
        corpus.HDFC_CARD_FUEL,
        corpus.HDFC_CARD_BILL_PAID,
        corpus.UNKNOWN_HEAD,
        corpus.HDFC_UPI_SWIGGY,
        corpus.HDFC_NEFT_LOW_CONFIDENCE,
    )
    accounts = await finance_service.list_accounts(db, sample_user.id)
    assert sorted((a.name, a.kind, a.last4, a.institution) for a in accounts) == [
        ("HDFC Bank", "bank", "4321", "HDFC Bank"),
        ("HDFC Bank Credit Card", "credit_card", "2210", "HDFC Bank"),
    ]
    assert all(account.discovered for account in accounts)
    bank = next(account for account in accounts if account.kind == "bank")
    assert bank.balance_minor == 12_345_650


async def test_an_older_balance_line_never_regresses_a_newer_one(db, sample_user):
    account = await finance_service.create_account(
        db,
        sample_user.id,
        {
            "name": "HDFC Bank",
            "kind": "bank",
            "institution": "HDFC Bank",
            "last4": "4321",
            "balance_minor": 99_00,
            "balance_as_of": datetime(2026, 11, 14, 0, 0),
        },
    )
    await db.commit()
    await _run(db, sample_user.id, corpus.HDFC_NEFT_LOW_CONFIDENCE)
    await db.refresh(account)
    assert account.balance_minor == 99_00
    assert account.discovered is False  # an owner account stays confirmed


async def test_an_archived_account_is_not_rediscovered(db, sample_user):
    archived = await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "Old card", "kind": "credit_card", "institution": "HDFC Bank", "last4": "2210"},
    )
    await finance_service.update_account(db, sample_user.id, archived, {"is_archived": True})
    await db.commit()
    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review" and row.account_id is None
    assert len(await finance_service.list_accounts(db, sample_user.id, include_archived=True)) == 1


# --- Payee rules win over the model --------------------------------------------


async def test_a_payee_rule_wins_over_the_models_suggestion(db, sample_user):
    heads = {head.name: head.id for head in await finance_service.list_heads(db, sample_user.id)}
    await finance_service.create_payee_rule(
        db,
        sample_user.id,
        {
            "match_key": "Swiggy",
            "head_id": heads["Groceries"],
            "direction": "expense",
            "tags": ["instamart"],
            "title": "Swiggy Instamart",
        },
    )
    await db.commit()
    unsure = corpus.Email(
        **{
            **corpus.HDFC_UPI_SWIGGY.__dict__,
            "llm": {**corpus.HDFC_UPI_SWIGGY.llm, "confidence": 0.5, "head": "Shopping"},
        }
    )
    llm = corpus.RecordedLLM([unsure])
    await _run(db, sample_user.id, unsure, llm=llm)
    (row,) = await _rows(db, sample_user.id)
    # The owner taught this payee: it books, with the rule's Head/title/tags.
    assert row.status == "posted"
    assert await _head_name(db, sample_user.id, row.head_id) == "Groceries"
    assert row.title == "Swiggy Instamart" and row.tags == ["instamart"]
    assert (
        "- Swiggy: head=Groceries, direction=expense, title=Swiggy Instamart" in (llm.prompts[0][1])
    )


# --- Investments --------------------------------------------------------------


async def test_a_sip_confirmation_reclassifies_its_bank_debit_as_invested(db, sample_user):
    await _run(db, sample_user.id, corpus.ZERODHA_DEBIT)
    (debit,) = await _rows(db, sample_user.id)
    assert debit.direction == "transfer" and debit.status == "posted"

    report = await _run(db, sample_user.id, corpus.ZERODHA_SIP)
    assert report.by_status == {"merged": 1}
    (row,) = await _rows(db, sample_user.id)
    assert row.id == debit.id
    assert row.direction == "investment" and row.status == "posted"
    assert row.user_edited is False
    kinds = [
        item.kind for item in await finance_service.transaction_evidence(db, sample_user.id, row)
    ]
    assert sorted(kinds) == ["bank_alert", "investment"]


async def test_a_sip_confirmation_alone_stages_until_its_debit_arrives(db, sample_user):
    await _run(db, sample_user.id, corpus.GROWW_SIP_FIRST)
    (staged,) = await _rows(db, sample_user.id)
    assert staged.status == "needs_review" and staged.direction == "investment"
    assert staged.counterparty == "Groww" and staged.account_id is None
    assert staged.review_question == "Did ₹2,500 to Groww go into an investment?"

    report = await _run(db, sample_user.id, corpus.GROWW_DEBIT_LATER)
    assert report.by_status == {"merged": 1}
    (row,) = await _rows(db, sample_user.id)
    assert row.id == staged.id
    assert row.status == "posted" and row.direction == "investment"
    account = await finance_service.get_account(db, sample_user.id, row.account_id)
    assert (account.name, account.last4) == ("Axis Bank", "5566")
    month = await finance_service.month_cash_flow(db, sample_user.id, month="2026-11")
    assert month.invested_minor == 250_000 and month.spent_minor == 0


async def test_an_equal_amount_restaurant_bill_is_never_called_an_investment(db, sample_user):
    await _run(db, sample_user.id, corpus.AXIS_UPI_ZEPTO)  # ₹2,000 at Zepto
    sip = corpus.Email(
        **{
            **corpus.GROWW_SIP_FIRST.__dict__,
            "id": "groww-2000",
            "body": corpus.GROWW_SIP_FIRST.body.replace("₹2,500.00", "₹2,000.00"),
            "llm": {**corpus.GROWW_SIP_FIRST.llm, "amount": "₹2,000.00"},
        }
    )
    await _run(db, sample_user.id, sip, llm=corpus.RecordedLLM([sip]))
    rows = await _rows(db, sample_user.id)
    zepto = next(row for row in rows if row.external_ref == corpus.AXIS_UPI_ZEPTO.id)
    assert zepto.direction == "expense"
    assert {row.status for row in rows if row.id != zepto.id} == {"needs_review"}


# --- The pass: bounded, isolated, never inside a write transaction -----------


async def test_a_failing_record_is_retried_then_marked_failed_without_blocking_others(
    db, sample_user
):
    llm = corpus.RecordedLLM(fail={corpus.HDFC_CARD_FUEL.id})
    report = await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL, corpus.AXIS_UPI_ZEPTO, llm=llm)
    assert report.failed == 1 and report.by_status == {"posted": 1}
    record = await _record(db, sample_user.id, corpus.HDFC_CARD_FUEL.id)
    assert record.parse_state == "pending" and record.parse_attempts == 1

    for _ in range(2):
        await processor.process_pending(db, sample_user.id, llm=llm)
    await db.refresh(record)
    assert record.parse_state == "failed" and record.parse_attempts == 3
    assert record.parse_note == "Extraction failed (TimeoutError)."
    report = await processor.process_pending(db, sample_user.id, llm=llm)
    assert report.processed == 0 and report.failed == 0


async def test_the_model_is_never_called_inside_a_write_transaction(db, sample_user):
    seen: list[bool] = []

    class Watching(corpus.RecordedLLM):
        async def complete(self, *args, **kwargs):
            seen.append(db.in_transaction())
            return await super().complete(*args, **kwargs)

    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL, corpus.AXIS_UPI_ZEPTO, llm=Watching())
    assert seen == [False, False]


async def test_a_pass_is_capped_and_newest_first(db, sample_user):
    await _store(db, sample_user.id, corpus.SBI_SALARY, corpus.HDFC_CARD_FUEL, corpus.HDFC_OTP)
    report = await processor.process_pending(db, sample_user.id, llm=corpus.RecordedLLM(), limit=2)
    assert report.processed == 2
    salary = await _record(db, sample_user.id, corpus.SBI_SALARY.id)
    assert salary.parse_state == "pending"  # the oldest waits for the next pass


async def test_a_second_pass_never_rebooks(db, sample_user):
    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL)
    report = await processor.process_pending(db, sample_user.id, llm=corpus.RecordedLLM())
    assert report.processed == 0
    assert len(await _rows(db, sample_user.id)) == 1


async def test_bodies_never_reach_logs_audit_or_telemetry(db, sample_user, caplog):
    with caplog.at_level(logging.DEBUG):
        await _run(db, sample_user.id, corpus.HDFC_NEFT_LOW_CONFIDENCE)
    assert "RAJESH" not in caplog.text and "25,000" not in caplog.text
    audit = (await db.execute(select(AiAuditLog))).scalar_one()
    assert audit.action_type == "finance_email_extract"
    assert "RAJESH" not in json.dumps(audit.output_data) + audit.input_summary
    assert audit.output_data["amount_verified"] is True
    call = (await db.execute(select(LLMCall))).scalars().all()
    # The recorded stub is not a LiteLLM client, so no telemetry row is written;
    # the scope is still opened with the extraction purpose.
    assert call == []


async def test_telemetry_scope_carries_the_extraction_purpose(db, sample_user, monkeypatch):
    purposes: list[str] = []

    class Measuring(corpus.RecordedLLM):
        async def complete(self, *args, **kwargs):
            from app.ai import telemetry

            purposes.append(telemetry.current_scope().purpose)
            return await super().complete(*args, **kwargs)

    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL, llm=Measuring())
    assert purposes == ["finance_email_extraction"]


# --- Scheduling ---------------------------------------------------------------


async def test_the_extraction_job_is_registered_and_swallows_errors(monkeypatch):
    scheduler_module.register_jobs()
    job = scheduler_module.scheduler.get_job("finance_email_extract")
    assert job is not None and job.max_instances == 1
    assert str(job.trigger.fields[job.trigger.FIELD_NAMES.index("minute")]) == "*/5"

    async def boom(**kwargs):  # noqa: ARG001
        raise RuntimeError("down")

    monkeypatch.setattr(processor, "process_all_pending", boom)
    await scheduler_module._finance_email_extract_job()  # must not raise


async def test_extraction_runs_right_after_each_gmail_sync(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core import db as db_module
    from app.core.models import User
    from tests.conftest import test_session

    async with test_session() as session:
        user = User(email="sync@e.com", password_hash="x", name="S")
        session.add(user)
        await session.flush()
        session.add(
            FinanceGmailConnection(
                user_id=user.id,
                email="a@e.com",
                refresh_token_encrypted=encrypt_secret("t"),
                scopes="s",
                status="active",
            )
        )
        await session.commit()
        user_id = user.id

    @asynccontextmanager
    async def factory():
        async with test_session() as session:
            yield session

    order: list[str] = []

    async def fake_sync(db, uid, **kwargs):  # noqa: ARG001
        order.append(f"sync:{uid}")
        return gmail_service.SyncReport(status="synced", stored=1)

    async def fake_process(db, uid, **kwargs):  # noqa: ARG001
        order.append(f"extract:{uid}")
        return processor.ProcessReport()

    monkeypatch.setattr(db_module, "async_session", factory)
    monkeypatch.setattr(gmail_service, "sync_user", fake_sync)
    monkeypatch.setattr(processor, "process_pending", fake_process)

    await gmail_service.sync_all_connections()
    assert order == [f"sync:{user_id}", f"extract:{user_id}"]


async def test_process_all_pending_isolates_owners(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core import db as db_module
    from app.core.models import User
    from tests.conftest import test_session

    async with test_session() as session:
        users = [User(email=f"p{i}@e.com", password_hash="x", name="P") for i in range(2)]
        session.add_all(users)
        await session.flush()
        for user in users:
            session.add(
                FinanceSourceRecord(
                    user_id=user.id,
                    source="gmail",
                    external_message_id=f"m-{user.id}",
                    parse_state="pending",
                )
            )
        await session.commit()
        ids = [user.id for user in users]

    @asynccontextmanager
    async def factory():
        async with test_session() as session:
            yield session

    async def fake_process(db, uid, **kwargs):  # noqa: ARG001
        if uid == ids[0]:
            raise RuntimeError("boom")
        return processor.ProcessReport(processed=3)

    monkeypatch.setattr(db_module, "async_session", factory)
    monkeypatch.setattr(processor, "process_pending", fake_process)
    assert await processor.process_all_pending() == {"users": 1, "processed": 3, "failed": 1}


async def test_a_debit_and_its_sip_confirmation_in_one_pass_book_one_investment(db, sample_user):
    # Newest first: the low-confidence debit stages, then the confirmation answers it.
    report = await _run(db, sample_user.id, corpus.GROWW_SIP_FIRST, corpus.GROWW_DEBIT_LATER)
    assert sorted(report.by_status.items()) == [("merged", 1), ("staged", 1)]
    (row,) = await _rows(db, sample_user.id)
    assert row.direction == "investment" and row.status == "posted"
    assert row.account_id is not None


def test_the_corpus_is_unambiguous_for_the_recorded_model():
    subjects = [email.subject for email in corpus.ALL_EMAILS]
    ids = [email.id for email in corpus.ALL_EMAILS]
    assert len(set(subjects)) == len(subjects) and len(set(ids)) == len(ids)
