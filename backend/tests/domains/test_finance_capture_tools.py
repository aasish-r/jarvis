"""Owner tooling over stored evidence (#354): reparse stats and anonymised export.

Both commands print aggregates only; the export replaces every identifier with a
consistent fake while amounts, merchants, dates and layout survive — so an
exported email still verifies exactly as the original did.
"""

import json

from sqlalchemy import select

from app.domains.finance.capture import tools, verify
from app.domains.finance.capture.amounts import body_amounts
from app.domains.finance.capture.anonymize import Anonymizer
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import FinanceSourceRecord
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _run, _store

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

    stats = await tools.reparse(db, sample_user.id, dry_run=True, llm=corpus.RecordedLLM())

    assert stats["emails"] == 5 and stats["failed"] == 0
    assert stats["by_kind"] == {"card_alert": 3, "otp": 1, "upi_alert": 1}
    assert stats["would_post"] == 1 and stats["would_stage"] == 1
    assert stats["actions"] == {"book": 1, "evidence": 2, "ignore": 1, "stage": 1}
    assert stats["amount"] == {"verified": 3, "unverified": 1}
    assert stats["sender"] == {"trusted": 3, "untrusted": 1}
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
    assert stats["outcomes"] == {"refreshed": 1, "ignored": 1}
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
