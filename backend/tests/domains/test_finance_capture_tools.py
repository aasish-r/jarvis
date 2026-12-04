"""Owner tooling over stored evidence (#354): reparse stats and anonymised export.

Both commands print aggregates only; the export replaces every identifier with a
consistent fake while amounts, merchants, dates and layout survive — so an
exported email still verifies exactly as the original did.
"""

import json
from dataclasses import replace

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline, tools, verify
from app.domains.finance.capture.amounts import body_amounts
from app.domains.finance.capture.anonymize import Anonymizer, leaks
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_account_proof import _icici_2026
from tests.domains.test_finance_email_pipeline import _head_name, _record, _rows, _run, _store

# --- Anonymizer ---------------------------------------------------------------


def test_identifiers_become_consistent_fakes_and_money_survives():
    anon = Anonymizer(owner_names=["Aasish Rampalli"], person_names=["RAJESH KUMAR"])
    body = (
        "Dear Aasish Rampalli, Rs. 25,000.00 has been debited from your account No. XXXX4321 "
        "on 13-11-2026 towards NEFT to RAJESH KUMAR (ref N317265432198765). Call 9876543210 "
        "or write to aasish.r@gmail.com. VPA rajesh.k@okhdfcbank. Card ending 4321. "
        "PAN ABCDE1234F. Avl Bal Rs. 1,23,456.50. Help 18002586161 alerts@hdfcbank.net"
    )
    out = anon.text(body)
    for secret in (
        "Aasish",
        "Rampalli",
        "4321",
        "RAJESH",
        "N317265432198765",
        "9876543210",
        "aasish.r@gmail.com",
        "rajesh.k@",
        "ABCDE1234F",  # pragma: allowlist secret
    ):
        assert secret not in out, secret
    # Money, dates, the bank's own address and helpline stay.
    assert "Rs. 25,000.00" in out and "Rs. 1,23,456.50" in out
    assert "13-11-2026" in out and "18002586161" in out and "alerts@hdfcbank.net" in out
    assert body_amounts(out) == body_amounts(body)
    # The same account digits map to the same fake everywhere.
    fake = anon.digits("4321")
    assert out.count(fake) == 2 and len(fake) == 4
    assert "Person A" in out and "@okhdfcbank" in out


@pytest.mark.parametrize(
    ("secret", "body"),
    [
        ("4111 1111 1111 1234", "Card 4111 1111 1111 1234 was used for Rs.500.00."),
        ("1234-5678-9012", "Aadhaar 1234-5678-9012 linked."),
        ("98765 43210", "Call 98765 43210 for help with Rs.500.00."),
        ("987-654-3210", "Call 987-654-3210 now."),
        ("abcde1234f", "PAN abcde1234f on file."),  # pragma: allowlist secret
        ("6316 1234 5678", "UPI ref 6316 1234 5678 for Rs.450.00."),
        ("7766554", "Customer ID 7766554 debited Rs.450.00."),
        ("88123456", "CRN: 88123456. IMPS ref 51234567."),
        ("ZPT-88123", "Invoice ZPT-88123 total Rs.2,000.00."),
        ("RAJESH KUMAR SHARMA", "Dear Rajesh Kumar Sharma, paid. RAJESH KUMAR SHARMA ok."),
    ],
)
def test_harder_identifiers_are_replaced_and_money_stays(secret, body):
    anon = Anonymizer()
    out = anon.text(body)
    assert secret.lower() not in out.lower(), out
    assert body_amounts(out) == body_amounts(body)


def test_dates_and_helplines_survive_the_final_digit_scrub():
    body = "On 12-11-2026 and 2026-11-12, call 1800 258 6161 or 18002586161. Rs.1,23,456.50"
    assert Anonymizer().text(body) == body


def test_leaks_names_what_survived_never_the_values():
    found = leaks(
        "Dear Aasish, card 2210 Rs.2,210.00 mail aasish@x.com",
        owner_name="Aasish Rampalli",
        owner_email="aasish@x.com",
        last4s={"2210"},
    )
    assert found == ["owner_name", "owner_email", "account_last4"]
    assert leaks("Rs.2,210.00 spent", owner_name="A B", owner_email=None, last4s={"2210"}) == []


def test_the_stored_extraction_is_anonymised_with_the_same_mapping():
    anon = Anonymizer(person_names=["RAJESH KUMAR"])
    body = anon.text("Debited from XXXX4321 to RAJESH KUMAR ref 631612345678.")
    llm = anon.value(
        {
            "kind": "bank_alert",
            "amount": "Rs. 25,000.00",
            "account_last4": "4321",
            "counterparty": "RAJESH KUMAR",
            "reference_id": "631612345678",
        }
    )
    assert llm["amount"] == "Rs. 25,000.00"
    assert llm["account_last4"] in body and llm["reference_id"] in body
    assert llm["counterparty"] == "Person A" and "Person A" in body


def test_corpus_emails_still_verify_after_anonymisation():
    for email in corpus.SINGLE_EMAILS:
        anon = Anonymizer()
        body = anon.text(email.body)
        llm = anon.value(email.llm)
        before = verify.assess(
            EmailExtraction.model_validate(email.llm),
            body=email.body,
            dkim_domain=email.dkim,
            received_at=email.received,
        )
        after = verify.assess(
            EmailExtraction.model_validate(llm),
            body=body,
            dkim_domain=email.dkim,
            received_at=email.received,
        )
        assert (after.action, after.reasons) == (before.action, before.reasons), email.id


# --- reparse ------------------------------------------------------------------


async def test_reparse_dry_run_reports_aggregates_and_writes_nothing(db, sample_user):
    emails = (
        corpus.HDFC_CARD_FUEL,
        corpus.SPOOFED_NO_DKIM,
        corpus.AMOUNT_NOT_IN_BODY,
        corpus.HDFC_OTP,
        corpus.NO_ACCOUNT_DIGITS,
    )
    await _store(db, sample_user.id, *emails)

    llm = corpus.RecordedLLM()
    stats = await tools.reparse(db, sample_user.id, dry_run=True, llm=llm)

    assert stats["emails"] == 5 and stats["failed"] == 0
    # Code settles the spoofed mail and the OTP: three model calls, not five.
    assert stats["triaged_out"] == {"untrusted_sender": 1, "otp": 1}
    assert stats["llm_calls"] == 3 and len(llm.prompts) == 3
    assert stats["by_kind"] == {"card_alert": 2, "otp": 1, "other": 1, "upi_alert": 1}
    # The fuel alert is proven, and "using your … Card ending 2210" says the card
    # is the owner's: it would post without asking.
    assert stats["would_post"] == 1 and stats["would_stage"] == 1
    assert stats["reasons"] == {"amount_unverified": 1, "no_account": 1}
    assert stats["actions"] == {"book": 1, "evidence": 1, "stage": 1}
    assert stats["amount"] == {"verified": 2, "unverified": 1}
    assert stats["sender"] == {"trusted": 3}
    assert stats["bank_from_without_dkim"] == 1
    assert "RAJESH" not in json.dumps(stats) and "Rs." not in json.dumps(stats)
    records = (await db.execute(select(FinanceSourceRecord))).scalars().all()
    assert {record.parse_state for record in records} == {"pending"}
    assert (await db.execute(select(FinanceTransaction))).scalars().all() == []


async def test_reparse_refreshes_readings_and_never_books_twice(db, sample_user):
    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL, corpus.SPOOFED_NO_DKIM)
    # A better model now reads the spoofed mail as "other": refreshed, never booked.
    better = corpus.RecordedLLM(
        [
            corpus.HDFC_CARD_FUEL,
            corpus.Email(**{**corpus.SPOOFED_NO_DKIM.__dict__, "llm": {"kind": "other"}}),
        ]
    )
    stats = await tools.reparse(db, sample_user.id, dry_run=False, llm=better)
    assert stats["outcomes"] == {"refreshed": 1, "triaged": 1}
    rows = (await db.execute(select(FinanceTransaction))).scalars().all()
    assert len(rows) == 1
    spoofed = (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.external_message_id == corpus.SPOOFED_NO_DKIM.id
            )
        )
    ).scalar_one()
    assert spoofed.kind == "other" and spoofed.parse_state == "ignored"


# --- export-fixtures ----------------------------------------------------------


async def test_export_fixtures_writes_anonymised_emails_with_their_readings(
    db, sample_user, tmp_path
):
    sample_user.name = "Aasish Rampalli"
    await _run(
        db,
        sample_user.id,
        corpus.HDFC_NEFT_LOW_CONFIDENCE,
        corpus.HDFC_CARD_FUEL,
        corpus.SWIGGY_RECEIPT,
        corpus.HDFC_OTP,
    )
    out = tmp_path / "fixtures.json"

    result = await tools.export_fixtures(db, sample_user, out=out, limit=3)

    assert result["written"] == 3
    exported = json.loads(out.read_text())
    assert len(exported["emails"]) == 3
    assert len({email["kind"] for email in exported["emails"]}) == 3  # one per kind first
    text = out.read_text()
    for secret in ("RAJESH", "4321", "2210", "N317265432198765", "631612345678"):
        assert secret not in text, secret
    neft = next(e for e in exported["emails"] if e["kind"] == "bank_alert")
    assert "Rs. 25,000.00" in neft["body"] and neft["llm"]["amount"] == "Rs. 25,000.00"
    assert neft["llm"]["account_last4"] in neft["body"]
    assert neft["llm"]["counterparty"] == "Person A" and "Owner" not in neft["sender"]


def test_the_cli_parses_both_commands():
    parser = tools._parser()
    args = parser.parse_args(["reparse", "--user-email", "a@b.c", "--dry-run", "--limit", "5"])
    assert (args.command, args.dry_run, args.limit) == ("reparse", True, 5)
    args = parser.parse_args(["export-fixtures", "--user-email", "a@b.c", "--out", "/tmp/x.json"])
    assert (args.command, args.limit) == ("export-fixtures", 200)


async def test_export_refuses_to_write_when_an_account_last4_survives(
    db, sample_user, tmp_path, monkeypatch
):
    await _run(db, sample_user.id, corpus.HDFC_CARD_FUEL)
    # Simulate an anonymiser gap: nothing is replaced.
    monkeypatch.setattr(Anonymizer, "text", lambda self, value: value)
    out = tmp_path / "fixtures.json"
    with pytest.raises(SystemExit, match="account_last4"):
        await tools.export_fixtures(db, sample_user, out=out, limit=5)
    assert not out.exists()


# --- fastag-repair (#565) -----------------------------------------------------


def _toll(id: str, clock: str) -> corpus.Email:
    email = _icici_2026(id, occurred_at_text=f"Dec 03, 2026 {clock} a.m")
    return replace(email, body=email.body.replace("10:06:00 a.m", f"{clock} a.m"))


async def _tolls_gone_wrong(db, user_id):
    """Two tolls booked the old way, one correct toll and one non-FASTag spend."""
    on_bank, as_transfer, correct = (
        _toll("t-bank", "10:06:00"),
        _toll("t-transfer", "11:20:00"),
        _toll("t-correct", "12:30:00"),
    )
    everything = (on_bank, as_transfer, correct, corpus.HDFC_CARD_FUEL)
    await _run(db, user_id, *everything, llm=corpus.RecordedLLM(list(everything)))
    rows = {
        record.external_message_id: row
        for row in await _rows(db, user_id)
        for record in [await _record(db, user_id, row.external_ref)]
    }
    bank = await finance_service.create_account(
        db,
        user_id,
        {"name": "ICICI Bank ••9947", "kind": "bank", "institution": "ICICI Bank", "last4": "9947"},
    )
    broken = rows["t-bank"]
    broken.account_id, broken.title, broken.tags, broken.head_id = bank.id, None, [], None
    moved = rows["t-transfer"]
    moved.direction, moved.title, moved.tags, moved.head_id = "transfer", None, [], None
    await db.commit()
    return rows, (on_bank, as_transfer, correct), bank


async def _snapshot(db, user_id):
    return [
        (r.id, r.account_id, r.direction, r.head_id, r.title, tuple(r.tags or []), r.amount_minor)
        for r in await _rows(db, user_id)
    ]


async def test_fastag_repair_rebooks_wrong_tolls_in_place(db, sample_user):
    user_id = sample_user.id
    rows, emails, _bank = await _tolls_gone_wrong(db, user_id)
    untouched = {
        key: await _snapshot_of(db, rows[key]) for key in ("t-correct", corpus.HDFC_CARD_FUEL.id)
    }
    amounts = {key: row.amount_minor for key, row in rows.items()}
    count = len(await _rows(db, user_id))

    stats = await tools.fastag_repair(
        db, user_id, dry_run=False, llm=corpus.RecordedLLM(list(emails))
    )

    assert stats["candidates"] == 2
    assert stats["outcomes"] == {"fixed": 2}
    assert stats["moved"] == {"bank -> wallet": 1, "wallet -> wallet": 1}
    assert len(await _rows(db, user_id)) == count  # never a new row
    for key in ("t-bank", "t-transfer"):
        row = await db.get(FinanceTransaction, rows[key].id, populate_existing=True)
        account = await finance_service.get_account(db, user_id, row.account_id)
        assert (account.kind, account.last4) == ("wallet", "5569")
        assert row.direction == "expense" and row.amount_minor == amounts[key]
        assert row.title == "Toll at Kokapet toll plaza" and row.tags[:2] == ["car", "toll"]
        assert await _head_name(db, user_id, row.head_id) == "Travel"
        candidate = await pipeline.candidate_for_source(
            db, user_id, (await _record(db, user_id, key)).id
        )
        assert candidate.reference_id.startswith("toll:TG08BG5569:")
        assert candidate.direction == "expense"
    for key, before in untouched.items():
        row = await db.get(FinanceTransaction, rows[key].id, populate_existing=True)
        assert await _snapshot_of(db, row) == before

    # A second run finds nothing to repair, and no model call.
    llm = corpus.RecordedLLM(list(emails))
    again = await tools.fastag_repair(db, user_id, dry_run=False, llm=llm)
    assert again["candidates"] == 0 and again["outcomes"] == {} and llm.prompts == []


async def _snapshot_of(db, row):
    return (row.account_id, row.direction, row.head_id, row.title, tuple(row.tags or []))


async def test_fastag_repair_fixes_a_toll_with_a_merged_duplicate_alert(db, sample_user):
    user_id = sample_user.id
    first, repeat = _toll("t-first", "10:06:00"), _toll("t-repeat", "10:06:00")
    await _run(db, user_id, first, repeat, llm=corpus.RecordedLLM([first, repeat]))
    (row,) = await _rows(db, user_id)  # the repeat alert merged into the toll
    others = await db.execute(
        select(FinanceCaptureCandidate).where(
            FinanceCaptureCandidate.transaction_id == row.id,
            FinanceCaptureCandidate.source_record_id != (await _record(db, user_id, "t-first")).id,
        )
    )
    assert others.scalars().first() is not None
    bank = await finance_service.create_account(
        db,
        user_id,
        {"name": "ICICI Bank ••9947", "kind": "bank", "institution": "ICICI Bank", "last4": "9947"},
    )
    row.account_id, row.title, row.tags, row.head_id = bank.id, None, [], None
    await db.commit()

    stats = await tools.fastag_repair(
        db, user_id, dry_run=False, llm=corpus.RecordedLLM([first, repeat])
    )

    assert stats["outcomes"] == {"fixed": 1}
    row = await db.get(FinanceTransaction, row.id, populate_existing=True)
    account = await finance_service.get_account(db, user_id, row.account_id)
    assert (account.kind, account.last4) == ("wallet", "5569")


async def test_fastag_repair_dry_run_calls_the_model_and_writes_nothing(db, sample_user):
    user_id = sample_user.id
    _rows_, emails, _bank = await _tolls_gone_wrong(db, user_id)
    before = await _snapshot(db, user_id)
    readings = {
        record.id: record.extraction_encrypted
        for record in (await db.execute(select(FinanceSourceRecord))).scalars()
    }
    llm = corpus.RecordedLLM(list(emails))

    stats = await tools.fastag_repair(db, user_id, dry_run=True, llm=llm)

    assert stats["outcomes"] == {"would_fix": 2}
    assert stats["moved"] == {"bank -> wallet": 1, "wallet -> wallet": 1}
    assert len(llm.prompts) == 2
    assert await _snapshot(db, user_id) == before
    after = {
        record.id: record.extraction_encrypted
        for record in (await db.execute(select(FinanceSourceRecord))).scalars()
    }
    assert after == readings
    out = json.dumps(stats)
    assert "TG08" not in out and "Kokapet" not in out and "9947" not in out


async def test_fastag_repair_leaves_a_row_the_new_reading_does_not_call_a_toll(db, sample_user):
    user_id = sample_user.id
    rows, emails, _bank = await _tolls_gone_wrong(db, user_id)
    not_toll = [
        replace(email, llm={**email.llm, "fastag": None}) if email.id == "t-bank" else email
        for email in emails
    ]
    before = await _snapshot_of(db, rows["t-bank"])

    stats = await tools.fastag_repair(db, user_id, dry_run=False, llm=corpus.RecordedLLM(not_toll))

    assert stats["outcomes"] == {"fixed": 1, "not_a_toll": 1}
    row = await db.get(FinanceTransaction, rows["t-bank"].id, populate_existing=True)
    assert await _snapshot_of(db, row) == before


async def test_fastag_repair_counts_a_failed_model_call_and_goes_on(db, sample_user):
    user_id = sample_user.id
    _rows_, emails, _bank = await _tolls_gone_wrong(db, user_id)

    stats = await tools.fastag_repair(
        db, user_id, dry_run=False, llm=corpus.RecordedLLM(list(emails), fail={"t-bank"})
    )

    assert stats["outcomes"] == {"fixed": 1, "failed": 1}


def test_fastag_repair_is_a_command():
    args = tools._parser().parse_args(["fastag-repair", "--user-email", "a@b.c", "--dry-run"])
    assert (args.command, args.dry_run) == ("fastag-repair", True)
