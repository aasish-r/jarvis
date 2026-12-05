"""The bank's own words confirm the owner's account; "Not mine" lives in settings.

"Why do we need a not mine option? All transactions done in my account would be
mine right?" — the owner. An account Jarvis finds from a DKIM-signed alert is
confirmed by code when the alert itself says the digits are the owner's own
("debited from your A/c XX9556", "your HDFC Bank Credit Card ending 9649",
"credited to your account XX1234", "Card no. XX8003" on the issuer's charge
alert, the FASTag the issuer charged). It asks only when the digits could be
someone else's: only the other leg's ("to A/c XX4321"), an add-on card, or digits
another of the owner's accounts has as a different kind or bank.

``requeue-v2`` applies this once to rows already waiting, re-reads tolls booked as
the model saw them (Head "Fuel", no account), and drops the retired "Not mine"
answer. ICICI FASTag alerts that name no vehicle (subject "ICICI Bank FASTag
transaction alert") are tolls by a subject cue. All bodies are SYNTHETIC; digits,
vehicles and references are fakes.
"""

import json
from dataclasses import replace
from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import (
    accounts,
    fastag,
    own_money,
    pipeline,
    processor,
    requeue,
    verify,
)
from app.domains.finance.capture.candidate import ParsedCandidate
from app.domains.finance.capture.crypto import decrypt_body, encrypt_body
from app.domains.finance.capture.extraction import PROMPT_VERSION, EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _record, _rows, _run, _store

HDFC = "hdfcbank.bank.in"
ICICI = "icici.bank.in"
NOW = datetime(2026, 11, 14, 6, 0)


def _email(id, body, *, dkim=HDFC, subject=None, sender=None, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender=sender or "HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject=subject or f"Alert ({id})",
        dkim=dkim,
        received=NOW,
        body=body,
        llm=corpus._alert(**{"occurred_on": "2026-11-14", **llm}),
    )


def _assess(email: corpus.Email) -> verify.Assessment:
    return verify.assess(
        EmailExtraction.model_validate(email.llm),
        body=email.body,
        dkim_domain=email.dkim,
        received_at=email.received,
        subject=email.subject,
    )


BANK_DEBIT = _email(
    "bank-debit",
    "Dear Customer, Rs.500.00 has been debited from your A/c XX9556 to VPA shop@ybl "
    "CORNER SHOP on 14-11-26. Your UPI transaction reference number is 631712340001.",
    kind="upi_alert",
    amount="Rs.500.00",
    account_last4="9556",
    counterparty="CORNER SHOP",
    reference_id="631712340001",
)
CARD_CHARGE = _email(
    "card-charge",
    "Dear Card Member, Thank you for using your HDFC Bank Credit Card ending 9649 for "
    "Rs.1,250.00 at AMAZON on 14-11-2026 10:02:11.",
    kind="card_alert",
    amount="Rs.1,250.00",
    account_last4="9649",
    merchant="AMAZON",
)
BANK_CREDIT = _email(
    "bank-credit",
    "Dear Customer, Rs.5,000.00 has been credited to your account XX1234 on 14-11-26 by "
    "NEFT from ACME LTD.",
    kind="bank_alert",
    direction="credit",
    transaction_type="income",
    amount="Rs.5,000.00",
    account_last4="1234",
    counterparty="ACME LTD",
)
ICICI_CARD = _email(
    "icici-card",
    "Dear Customer, Transaction alert for your ICICI Bank Credit Card. Card no. XX8003, "
    "INR 640.00 spent at SWIGGY on 14-Nov-26.",
    dkim=ICICI,
    sender="ICICI Bank <credit_cards@icici.bank.in>",
    kind="card_alert",
    amount="INR 640.00",
    account_last4="8003",
    merchant="SWIGGY",
)
CARD_PAYMENT = corpus.HDFC_CARD_BILL_PAID
COUNTERPARTY_ONLY = _email(
    "counterparty-only",
    "Dear Customer, Rs.2,000.00 has been sent to A/c XX4321 of RAVI KUMAR on 14-11-26 via "
    "IMPS. IMPS reference 431812340001.",
    kind="bank_alert",
    amount="Rs.2,000.00",
    account_last4="4321",
    counterparty="RAVI KUMAR",
)
OTHER_LEG = _email(
    "other-leg",
    "Dear Customer, Rs.2,000.00 has been debited from A/c XX9556 to A/c XX4321 on 14-11-26.",
    kind="bank_alert",
    amount="Rs.2,000.00",
    account_last4="4321",
    counterparty="RAVI KUMAR",
)
ADD_ON = _email(
    "add-on",
    "Dear Card Member, Thank you for using your HDFC Bank Add-on Credit Card ending 7777 for "
    "Rs.300.00 at CAFE on 14-11-2026 12:00:00.",
    kind="card_alert",
    amount="Rs.300.00",
    account_last4="7777",
    merchant="CAFE",
)


# --- 1. Each proof form confirms the account ------------------------------------


@pytest.mark.parametrize(
    "email",
    [BANK_DEBIT, CARD_CHARGE, BANK_CREDIT, ICICI_CARD, CARD_PAYMENT],
    ids=lambda email: email.id,
)
def test_the_alerts_own_words_prove_the_account_is_the_owners(email):
    assessment = _assess(email)
    assert assessment.account_last4 == email.llm["account_last4"]
    assert assessment.account_owned


@pytest.mark.parametrize(
    "email", [COUNTERPARTY_ONLY, OTHER_LEG, ADD_ON], ids=lambda email: email.id
)
def test_digits_that_could_be_someone_elses_prove_nothing(email):
    assessment = _assess(email)
    assert assessment.action in (verify.BOOK, verify.STAGE)
    assert not assessment.account_owned


def test_an_unverified_sender_never_proves_an_account():
    spoofed = corpus.Email(**{**BANK_DEBIT.__dict__, "dkim": "hdfcbank.net.evil.com"})
    assert not _assess(spoofed).account_owned


@pytest.mark.parametrize(
    "email",
    [BANK_DEBIT, CARD_CHARGE, BANK_CREDIT, ICICI_CARD],
    ids=lambda email: email.id,
)
async def test_a_proven_account_is_confirmed_with_no_question(db, sample_user, email):
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    (account,) = await finance_service.list_accounts(db, sample_user.id)
    assert account.last4 == email.llm["account_last4"] and not account.discovered
    (row,) = await _rows(db, sample_user.id)
    assert not (row.review_question or "").startswith("Is ")
    candidate = (await db.execute(select(FinanceCaptureCandidate))).scalar_one()
    assert "new_account" not in (candidate.review_reasons or [])


async def test_counterparty_digits_still_ask_whose_account(db, sample_user):
    email = COUNTERPARTY_ONLY
    await _run(db, sample_user.id, email, llm=corpus.RecordedLLM([email]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review"
    assert row.review_question == "Is HDFC Bank ••4321 yours?"
    assert row.review_options == [{"label": "Yes, mine", "patch": {"account_answer": "mine"}}]
    (account,) = await finance_service.list_accounts(db, sample_user.id)
    assert account.discovered


async def test_an_add_on_card_still_asks(db, sample_user):
    await _run(db, sample_user.id, ADD_ON, llm=corpus.RecordedLLM([ADD_ON]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.review_question == "Is HDFC Bank ••7777 yours?"


@pytest.mark.parametrize(
    ("kind", "institution"),
    [("credit_card", "HDFC Bank"), ("bank", "ICICI Bank")],
    ids=["conflicting-kind", "conflicting-bank"],
)
async def test_digits_another_account_has_as_a_different_kind_or_bank_still_ask(
    db, sample_user, kind, institution
):
    await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "Mine", "kind": kind, "institution": institution, "last4": "9556"},
    )
    await db.commit()
    await _run(db, sample_user.id, BANK_DEBIT, llm=corpus.RecordedLLM([BANK_DEBIT]), own=False)
    (row,) = await _rows(db, sample_user.id)
    assert row.status == "needs_review"
    assert row.review_question == "Is HDFC Bank ••9556 yours?"
    found = next(
        a for a in await finance_service.list_accounts(db, sample_user.id) if a.name != "Mine"
    )
    assert found.discovered


async def test_no_row_offers_not_mine(db, sample_user):
    await _run(db, sample_user.id, ADD_ON, llm=corpus.RecordedLLM([ADD_ON]), own=False)
    for row in await _rows(db, sample_user.id):
        assert all("not_mine" not in str(option) for option in row.review_options or [])
    with pytest.raises(ValueError):
        await finance_service.update_transaction(
            db, sample_user.id, row, {"account_answer": "not_mine", "status": "posted"}
        )


# --- 2. ICICI FASTag alerts that name no vehicle ----------------------------------

ICICI_FASTAG_SUBJECT = "ICICI Bank FASTag transaction alert"


def _fastag(id, body, *, subject=ICICI_FASTAG_SUBJECT, **llm) -> corpus.Email:
    fields = {
        "kind": "bank_alert",
        "amount": "Rs. 20.00",
        "account_last4": None,
        "merchant": "Medchal toll plaza",
        "head": "Fuel",
        "tags": ["fastag", "toll", "car"],
        "confidence": 0.6,
        "occurred_at_text": "14-11-2026 10:22:05",
        "title": "Medchal toll",
        "fastag": "toll",
        **llm,
    }
    return _email(
        id,
        body,
        dkim=ICICI,
        subject=f"{subject} ({id})" if subject else f"Alert ({id})",
        sender="ICICI Bank <services@icici.bank.in>",
        **fields,
    )


NO_VEHICLE = _fastag(
    "fastag-no-vehicle",
    "Dear Customer, Rs. 20.00 has been debited from your FASTag account on 14-11-2026 "
    "10:22:05 at MEDCHAL TOLL PLAZA. Available balance is Rs. 480.00. - ICICI Bank",
)
FAR_FROM_AMOUNT = _fastag(
    "fastag-far",
    "Dear Customer,\nYour ICICI Bank FASTag has been debited.\nTransaction Amount: Rs. 20.00\n"
    "Date and time: 14-11-2026 10:22:05\nThis alert is sent to the mobile number and email "
    "registered with your FASTag. Please keep your FASTag wallet funded before you travel so "
    "that your journeys stay smooth and uninterrupted.\nPlaza Name: Medchal toll plaza\n"
    "Vehicle Number: TG08BG5569\nAvailable balance: Rs. 480.00",
    vehicle="TG08BG5569",
)


def test_a_fastag_subject_makes_a_toll_without_a_vehicle():
    assessment = _assess(NO_VEHICLE)
    assert "toll_key" in assessment.extras
    assert assessment.account_kind == "wallet" and assessment.account_last4 is None
    assert verify.NO_ACCOUNT not in assessment.reasons
    assert verify.LOW_CONFIDENCE not in assessment.reasons  # a toll is a spend by nature
    assert assessment.account_owned


def test_a_fastag_subject_makes_a_toll_when_the_plaza_is_far_from_the_amount():
    assessment = _assess(FAR_FROM_AMOUNT)
    assert assessment.extras["toll_vehicle"] == "TG08BG5569"
    assert assessment.extras["toll_plaza"] == "Medchal toll plaza"
    assert (assessment.account_kind, assessment.account_last4) == ("wallet", "5569")


# ICICI's real toll alert: its footer tells the holder how to recharge.
ICICI_REAL = _fastag(
    "fastag-real",
    "Dear Customer,\n\nYour ICICI Bank FASTag linked to Vehicle No. TG08BG5569 has been "
    "debited with 20.00 on 14-11-2026 at 10:22:05 for Toll Charges at Medchal toll plaza. "
    "The available Balance is 1132.00.\n\nIn case you have not carried out this transaction "
    "or for any other dispute or query, click here.\n\nIf you wish to recharge your FASTag, "
    "click here to view the details.\n\nTo recharge your FASTag using UPI, enter UPI ID as – "
    "netc.< Vehicle Registration Number >@icici\n\nSincerely,\n\nTeam ICICI Bank",
    amount="20.00",
    vehicle="TG08BG5569",
)


def test_the_recharge_advice_in_a_toll_alerts_footer_is_not_a_recharge():
    assessment = _assess(ICICI_REAL)
    assert assessment.extras["toll_plaza"] == "Medchal toll plaza"
    assert (assessment.account_kind, assessment.account_last4) == ("wallet", "5569")
    assert (assessment.direction, assessment.booking_type) == ("debit", "expense")
    assert verify.NO_ACCOUNT not in assessment.reasons


@pytest.mark.parametrize(
    ("body", "llm", "dkim"),
    [
        # The model did not call it a FASTag notice: no toll, whatever the wording.
        (NO_VEHICLE.body, {"fastag": None}, ICICI),
        # A recharge claim is never a toll.
        (NO_VEHICLE.body, {"fastag": "recharge"}, ICICI),
        # The claim of a sender that is not a verified bank counts for nothing.
        (NO_VEHICLE.body, {}, "example.com"),
        # The amount is not in the body: nothing is claimed.
        (NO_VEHICLE.body, {"amount": "Rs. 25.00"}, ICICI),
    ],
    ids=["not-claimed", "recharge-claim", "not-a-bank", "amount-unverified"],
)
def test_a_toll_needs_the_claim_the_bank_and_the_amount(body, llm, dkim):
    email = _fastag("excluded", body, **llm)
    assessment = verify.assess(
        EmailExtraction.model_validate(email.llm),
        body=body,
        dkim_domain=dkim,
        received_at=email.received,
        subject=email.subject,
    )
    assert "toll_key" not in assessment.extras


@pytest.mark.parametrize(
    "body",
    [
        "Reversal: Rs. 20.00 debited earlier at MEDCHAL TOLL PLAZA is being refunded. FASTag.",
        "Your FASTag toll of Rs. 20.00 at MEDCHAL TOLL PLAZA has failed.",
    ],
    ids=["reversal", "failed"],
)
def test_a_toll_the_body_says_was_reversed_or_failed_never_posts(body):
    assessment = _assess(_fastag("guarded", body))
    assert assessment.action != verify.BOOK and verify.FAILURE_LANGUAGE in assessment.reasons


async def test_icici_fastag_tolls_with_no_vehicle_post_on_the_issuers_tag(db, sample_user):
    user_id = sample_user.id
    second = _fastag(
        "fastag-no-vehicle-2",
        NO_VEHICLE.body.replace("10:22:05", "18:40:10"),
        occurred_at_text="14-11-2026 18:40:10",
    )
    emails = (NO_VEHICLE, second)
    await _run(db, user_id, *emails, llm=corpus.RecordedLLM(list(emails)), own=False)
    (wallet,) = await finance_service.list_accounts(db, user_id)
    assert (wallet.name, wallet.kind, wallet.last4) == ("ICICI FASTag", "wallet", None)
    assert not wallet.discovered
    travel = await finance_service.resolve_head(db, user_id, name="Travel", create=False)
    rows = await _rows(db, user_id)
    assert len(rows) == 2  # two passes through one plaza are two tolls
    for row in rows:
        assert row.status == "posted" and row.account_id == wallet.id
        assert row.head_id == travel.id and row.title == "Toll at Medchal toll plaza"
        assert row.tags[:2] == ["car", "toll"]


# ICICI's late-2026 toll alert (#565): the footer says "recharge" and gives an example plate.
ICICI_2026_BODY = (
    "Transaction of\n\n₹ 140.00\n\nICICI Bank FASTag 48199589\n\nLinked to vehicle: TG08BG5569"
    "\n\nOn: Dec 03, 2026\n\nAt: 10:06:00 a.m\n\nToll Plaza: Kokapet\n\nAvailable balance: "
    "₹ 902.00\n\nTo recharge your FASTag, click here\n\nOr through UPI: "
    "netc.<vehicle registration number>@icici\n\nFor example: netc.MH01ES1234@icici\n\n"
    "If you haven't initiated this transaction, raise a dispute by\nclicking here within 7 "
    "days of the transaction date.\n\nBy clicking on the raise dispute/recharge links, you "
    "will be redirected to the ICICI Bank app/website.\n\nClick here for Terms and "
    "Conditions\n\nReach out to us\n\n1800-1080\n\nFor further assistance\n\nWhatsApp us | "
    "Locate a branch\n\nThis is a system generated e-mail. Please do not reply."
)


def _icici_2026(id="icici-2026", **llm) -> corpus.Email:
    fields = {
        "amount": "₹ 140.00",
        "direction": "debit",
        "institution": "ICICI Bank FASTag",
        "merchant": "Kokapet Toll Plaza",
        "place": "Kokapet",
        "occurred_at_text": "Dec 03, 2026 10:06:00 a.m",
        "occurred_on": "2026-12-03",
        "transaction_type": "expense",
        "confidence": 0.9,
        "vehicle": "TG08BG5569",
        **llm,
    }
    email = _fastag(id, ICICI_2026_BODY, **fields)
    return replace(email, received=datetime(2026, 12, 3, 4, 40))


@pytest.mark.parametrize("transaction_type", ["expense", None, "transfer"])
def test_the_real_2026_icici_toll_is_a_toll_whatever_type_the_model_gave(transaction_type):
    assessment = _assess(_icici_2026(transaction_type=transaction_type))
    assert assessment.action == verify.BOOK and assessment.reasons == ()
    assert (assessment.account_kind, assessment.account_last4) == ("wallet", "5569")
    assert (assessment.direction, assessment.booking_type) == ("debit", "expense")
    assert assessment.extras["toll_vehicle"] == "TG08BG5569"
    assert assessment.extras["toll_plaza"] == "Kokapet Toll Plaza"
    assert fastag.pretty_plaza(assessment.extras["toll_plaza"]) == "Kokapet toll plaza"
    assert assessment.extras["toll_key"] == "toll:TG08BG5569:2026-12-03T10:06:00"


def test_an_example_plate_in_a_upi_handle_is_not_the_vehicle():
    assessment = _assess(_icici_2026(vehicle="MH01ES1234"))
    assert assessment.extras["toll_vehicle"] is None
    assert (assessment.account_kind, assessment.account_last4) == (
        "wallet",
        None,
    )  # the issuer's tag
    assert assessment.extras["toll_key"] == "toll:tag:2026-12-03T10:06:00"


def test_a_plate_that_is_not_in_the_body_is_not_used():
    assessment = _assess(_icici_2026(vehicle="KA01AB9999"))
    assert assessment.extras["toll_vehicle"] is None
    assert assessment.account_last4 is None and assessment.account_kind == "wallet"


def test_a_plaza_or_time_the_body_does_not_state_is_dropped():
    assessment = _assess(
        _icici_2026(
            merchant="Shamshabad Toll Plaza",
            place=None,
            occurred_at_text="Dec 03, 2026 11:45:00 a.m",
        )
    )
    assert assessment.extras["toll_plaza"] is None
    assert assessment.extras["toll_key"] is None  # no stated time: keyless, asked not merged


def test_a_toll_claim_from_a_sender_that_is_not_a_bank_books_nothing():
    email = _icici_2026()
    assessment = verify.assess(
        EmailExtraction.model_validate(email.llm),
        body=email.body,
        dkim_domain="example.com",
        received_at=email.received,
        subject=email.subject,
    )
    assert assessment.action == verify.EVIDENCE and "toll_key" not in assessment.extras
    assert assessment.account_kind != "wallet"


@pytest.mark.parametrize("word", ["reversed", "failed"])
def test_a_toll_claim_on_a_reversed_or_failed_alert_never_posts(word):
    body = ICICI_2026_BODY.replace("Transaction of", f"Your toll transaction was {word}:")
    email = _fastag("guard", body, vehicle="TG08BG5569", amount="₹ 140.00")
    assessment = _assess(email)
    assert assessment.action != verify.BOOK and verify.FAILURE_LANGUAGE in assessment.reasons


def test_a_recharge_claim_is_a_credit_transfer_on_the_wallet():
    body = (
        "Dear Customer, your ICICI Bank FASTag TG08BG5569 has been recharged with Rs.500.00 "
        "on 03-12-2026. Available balance is Rs.1,402.00."
    )
    email = _fastag(
        "recharge",
        body,
        fastag="recharge",
        vehicle="TG08BG5569",
        amount="Rs.500.00",
        direction="credit",
        transaction_type="income",
    )
    assessment = _assess(email)
    assert (assessment.direction, assessment.booking_type) == ("credit", "transfer")
    assert (assessment.account_kind, assessment.account_last4) == ("wallet", "5569")
    assert "toll_key" not in assessment.extras


# --- the model's FASTag claim must be grounded in the mail (#565 review) -------------

HDFC_RECHARGE_DEBIT = _email(
    "hdfc-recharge-debit",
    "Dear Customer, Rs.500.00 has been debited from your A/c XX9947 on 14-11-26 towards "
    "FASTAG RECHARGE PAYTM. Your UPI transaction reference number is 631712340009.",
    kind="bank_alert",
    amount="Rs.500.00",
    account_last4="9947",
    merchant="FASTAG RECHARGE PAYTM",
    transaction_type="expense",
    fastag="toll",
    vehicle=None,
)
GROCERY_DEBIT = _email(
    "grocery-debit",
    "Dear Customer, Rs.320.00 has been debited from your A/c XX9556 to VPA grocer@ybl "
    "FRESH GROCER on 14-11-26. Your UPI transaction reference number is 631712340010.",
    kind="upi_alert",
    amount="Rs.320.00",
    account_last4="9556",
    counterparty="FRESH GROCER",
    fastag="toll",
)
HDFC_CREDIT_NOT_RECHARGE = _email(
    "hdfc-credit-john",
    "Dear Customer, Rs.700.00 has been credited to your account XX1234 on 14-11-26 by UPI "
    "from JOHN.",
    kind="bank_alert",
    direction="credit",
    transaction_type="income",
    amount="Rs.700.00",
    account_last4="1234",
    counterparty="JOHN",
    fastag="recharge",
)


HDFC_GROUPED_RECHARGE_DEBIT = _email(
    "hdfc-grouped-recharge-debit",
    "Dear Customer, INR 1,500.00 has been debited from your A/c XX9947 on 14-11-26 towards "
    "FASTAG RECHARGE. Your UPI transaction reference number is 631712340011.",
    kind="bank_alert",
    amount="INR 1,500.00",
    account_last4="9947",
    merchant="Paytm",
    transaction_type="expense",
    fastag="toll",
    vehicle=None,
)


def test_a_toll_claim_on_a_comma_grouped_recharge_debit_is_not_a_toll():
    assessment = _assess(HDFC_GROUPED_RECHARGE_DEBIT)
    assert "toll_key" not in assessment.extras
    assert assessment.account_kind == "bank"


@pytest.mark.parametrize("amount", ["Rs. 500", "₹140", "Rs.140", "INR 1,500.00", "1 500"])
def test_pays_for_load_ignores_grouping_and_currency_marks(amount):
    digits = "".join(ch for ch in amount if ch.isdigit())
    body = f"{amount} has been debited towards FASTAG RECHARGE."
    assert fastag.pays_for_load(amount, body, ["Paytm"]) is (digits != "")


@pytest.mark.parametrize("email", [HDFC_RECHARGE_DEBIT, GROCERY_DEBIT])
def test_a_toll_claim_on_a_bank_debit_that_is_not_a_fastag_toll_is_ignored(email):
    assessment = _assess(email)
    assert "toll_key" not in assessment.extras
    assert assessment.account_kind == "bank" and assessment.direction == "debit"


def test_a_recharge_claim_on_a_bank_credit_naming_no_account_is_ignored():
    body = "Dear Customer, Rs.700.00 has been credited to your account on 14-11-26 from JOHN."
    email = replace(HDFC_CREDIT_NOT_RECHARGE, body=body)
    assessment = _assess(replace(email, llm={**email.llm, "account_last4": None}))
    assert assessment.account_kind == "bank" and assessment.extras == {}
    assert assessment.booking_type != "transfer"


def test_a_recharge_claim_on_a_plain_bank_credit_is_ignored():
    assessment = _assess(HDFC_CREDIT_NOT_RECHARGE)
    assert assessment.account_kind == "bank" and assessment.account_last4 == "1234"
    assert assessment.extras == {} and assessment.booking_type == "income"


def test_a_toll_claim_whose_payee_says_recharge_is_not_a_toll():
    email = replace(
        _icici_2026(merchant="FASTAG RECHARGE PAYTM", place=None),
        body=ICICI_2026_BODY.replace("Toll Plaza: Kokapet", "Toll Plaza: FASTAG RECHARGE PAYTM"),
    )
    assert "toll_key" not in _assess(email).extras


def test_the_holders_advice_lines_do_not_stop_a_real_toll():
    assessment = _assess(_icici_2026())  # "To recharge your FASTag, click here" is in the body
    assert assessment.extras["toll_vehicle"] == "TG08BG5569"
    assert (assessment.account_kind, assessment.account_last4) == ("wallet", "5569")


def test_a_recharge_claim_on_advice_wording_only_is_not_a_recharge():
    credit = _icici_2026(fastag="recharge", direction="credit", transaction_type="income")
    assessment = _assess(credit)  # only "To recharge your FASTag, click here"
    assert "toll_key" not in assessment.extras
    assert assessment.booking_type != "transfer"


def test_a_recharge_alert_that_names_a_bank_account_is_not_a_recharge():
    body = (
        "Dear Customer, Rs.500.00 has been credited to your account XX1234 on 03-12-2026 "
        "towards FASTag recharge."
    )
    email = _fastag(
        "recharge-bank",
        body,
        fastag="recharge",
        amount="Rs.500.00",
        direction="credit",
        transaction_type="income",
        account_last4="1234",
    )
    assessment = _assess(email)
    assert assessment.account_kind == "bank" and assessment.extras == {}


def test_a_recharge_claim_without_any_fastag_wording_is_ignored():
    body = "Dear Customer, Rs.500.00 has been added to your wallet on 03-12-2026."
    email = _fastag(
        "no-fastag",
        body,
        subject="Wallet alert",
        fastag="recharge",
        amount="Rs.500.00",
        direction="credit",
        transaction_type="income",
    )
    assert "toll_key" not in _assess(email).extras


def test_two_tolls_at_the_same_clock_time_am_and_pm_keep_two_keys():
    for stated, suffix in (("05:05:00 a.m", "05:05:00"), ("05:05:00 p.m", "17:05:00")):
        email = _icici_2026(occurred_at_text=f"Dec 03, 2026 {stated}")
        email = replace(email, body=email.body.replace("10:06:00 a.m", stated))
        key = _assess(email).extras["toll_key"]
        assert key == f"toll:TG08BG5569:2026-12-03T{suffix}"
        assert fastag.is_toll_key(key)


async def test_tolls_at_05_05_am_and_pm_are_two_rows(db, sample_user):
    user_id = sample_user.id
    emails = []
    for name, stated in (("am", "05:05:00 a.m"), ("pm", "05:05:00 p.m")):
        email = _icici_2026(f"t-{name}", occurred_at_text=f"Dec 03, 2026 {stated}")
        emails.append(replace(email, body=email.body.replace("10:06:00 a.m", stated)))
    await _run(db, user_id, *emails, llm=corpus.RecordedLLM(list(emails)), own=False)
    assert len(await _rows(db, user_id)) == 2


def test_a_toll_key_stored_before_the_meridiem_fix_is_still_a_toll_key():
    assert fastag.is_toll_key("toll:TG08BG5569:2026-12-03T05:05:00")


async def test_the_real_2026_icici_toll_posts_as_a_travel_expense_on_the_tag(db, sample_user):
    user_id = sample_user.id
    email = _icici_2026()
    await _run(db, user_id, email, llm=corpus.RecordedLLM([email]), own=False)
    (wallet,) = await finance_service.list_accounts(db, user_id)
    assert (wallet.name, wallet.kind, wallet.last4) == ("ICICI FASTag TG08BG5569", "wallet", "5569")
    (row,) = await _rows(db, user_id)
    assert (row.status, row.direction, row.amount_minor) == ("posted", "expense", 14_000)
    assert row.account_id == wallet.id and row.title == "Toll at Kokapet toll plaza"


async def _forget_the_fastag_claim(db, user_id):
    """Rewrite every stored reading as a pre-v3 one: no ``fastag``, no ``vehicle``."""
    records = (
        (
            await db.execute(
                select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    for record in records:
        stored = json.loads(decrypt_body(record.extraction_encrypted))
        stored["extraction"].pop("fastag", None)
        stored["extraction"].pop("vehicle", None)
        record.extraction_encrypted = encrypt_body(json.dumps(stored))
    await db.commit()


async def test_old_readings_without_the_fastag_claim_never_undo_a_booked_toll(db, sample_user):
    user_id = sample_user.id
    # Two tolls with no stated time: the first posts, the second waits on "a repeat?".
    first = _icici_2026("old-1", occurred_at_text="Dec 03, 2026")
    second = _icici_2026("old-2", occurred_at_text="Dec 03, 2026")
    await _run(db, user_id, first, second, llm=corpus.RecordedLLM([first, second]), own=False)
    before = {
        row.id: (row.account_id, row.direction, row.status, row.external_ref, row.amount_minor)
        for row in await _rows(db, user_id)
    }
    assert {state[2] for state in before.values()} == {"posted", "needs_review"}
    assert all(state[1] == "expense" for state in before.values())
    keys = (await db.execute(select(FinanceCaptureCandidate.reference_id))).scalars().all()
    assert keys and all(fastag.is_toll_key(key) for key in keys)
    (wallet,) = await finance_service.list_accounts(db, user_id)
    assert {state[0] for state in before.values()} == {wallet.id}

    await _forget_the_fastag_claim(db, user_id)
    await _set_requeue(db, user_id, "requeue-v1")
    await requeue.requeue_once(db, user_id)
    db.expire_all()
    after = {
        row.id: (row.account_id, row.direction, row.status, row.external_ref, row.amount_minor)
        for row in await _rows(db, user_id)
    }
    assert after == before  # the same wallet, expense type, key and amount
    assert len(await finance_service.list_accounts(db, user_id)) == 1


async def test_an_old_toll_reading_still_confirms_its_unconfirmed_fastag_wallet(db, sample_user):
    user_id = sample_user.id
    email = _icici_2026()
    await _run(db, user_id, email, llm=corpus.RecordedLLM([email]), own=False)
    (wallet,) = await finance_service.list_accounts(db, user_id)
    wallet.discovered = True  # found by an alert, not yet confirmed
    await db.commit()
    await _forget_the_fastag_claim(db, user_id)

    assert await requeue.confirm_proven_accounts(db, user_id) == 1
    db.expire_all()
    (wallet,) = await finance_service.list_accounts(db, user_id)
    assert not wallet.discovered


# --- 3. requeue-v2 ------------------------------------------------------------------


async def _markers(db, user_id, requeue_version):
    db.add(
        FinanceImportCursor(
            user_id=user_id, source="flow-backfill", watermark=own_money.BACKFILL_VERSION
        )
    )
    db.add(
        FinanceImportCursor(user_id=user_id, source="capture-requeue", watermark=requeue_version)
    )
    await db.commit()


async def _set_requeue(db, user_id, version):
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == user_id,
                FinanceImportCursor.source == "capture-requeue",
            )
        )
    ).scalar_one()
    marker.watermark = version
    await db.commit()


async def test_requeue_v2_confirms_proven_accounts_and_posts_what_waited_on_them(
    db, sample_user, monkeypatch
):
    user_id = sample_user.id
    await _markers(db, user_id, requeue.REQUEUE_VERSION)  # the pass itself must not run it yet

    # The v0.3.10 state: every discovered account asked.
    async def never(*args, **kwargs):  # noqa: ARG001
        return False

    monkeypatch.setattr(accounts, "confirm_owned", never)
    neft = corpus.HDFC_NEFT_LOW_CONFIDENCE
    emails = (corpus.HDFC_CARD_FUEL, corpus.UNKNOWN_HEAD, neft, ADD_ON)
    await _run(db, user_id, *emails, llm=corpus.RecordedLLM(list(emails)), own=False)
    waiting = await _rows(db, user_id, status="needs_review")
    assert len(waiting) == 4 and all(row.review_question.startswith("Is ") for row in waiting)
    # Rows stored before this change still offer "Not mine".
    for row in waiting:
        row.review_options = [
            *row.review_options,
            {"label": "Not mine", "patch": {"account_answer": "not_mine"}},
        ]
    await db.commit()
    monkeypatch.undo()

    await _set_requeue(db, user_id, "requeue-v1")
    await requeue.requeue_once(db, user_id)
    db.expire_all()
    by_last4 = {a.last4: a for a in await finance_service.list_accounts(db, user_id)}
    assert not by_last4["2210"].discovered and not by_last4["4321"].discovered
    assert by_last4["7777"].discovered  # an add-on card still asks
    rows = {row.external_ref: row for row in await _rows(db, user_id)}
    assert rows[corpus.HDFC_CARD_FUEL.id].status == "posted"
    assert rows[corpus.UNKNOWN_HEAD.id].status == "posted"
    # The NEFT row (money in from a person) waited on its type too: it asks that next.
    assert rows[neft.id].status == "needs_review"
    assert (
        rows[neft.id].review_question
        == "₹25,000 from RAJESH KUMAR — income, family or money moved?"
    )
    addon = rows[ADD_ON.id]
    assert addon.review_question == "Is HDFC Bank ••7777 yours?"
    assert addon.review_options == [{"label": "Yes, mine", "patch": {"account_answer": "mine"}}]

    marker = (
        await db.execute(
            select(FinanceImportCursor).where(FinanceImportCursor.source == "capture-requeue")
        )
    ).scalar_one()
    assert marker.watermark == requeue.REQUEUE_VERSION
    assert await requeue.confirm_proven_accounts(db, user_id) == 0
    assert await requeue.requeue_existing(db, user_id) == 0
    assert await requeue.fix_tolls(db, user_id) == 0
    assert await requeue.drop_not_mine(db, user_id) == 0
    assert await requeue.requeue_v2(db, user_id) == 0  # idempotent


async def _legacy_toll(db, user_id, email, *, posted: bool) -> str:
    """A toll as v0.3.9 booked it: Head "Fuel", no account, the model's title."""
    await _store(db, user_id, email)
    record = await _record(db, user_id, email.id)
    extraction = EmailExtraction.model_validate(email.llm)
    context = await processor.owner_context(db, user_id)
    await processor.apply_extraction(
        db, user_id, record, email.body, extraction, model="old", context=context, book=False
    )
    parsed = ParsedCandidate(
        parser_id="gmail-llm",
        parser_version=PROMPT_VERSION,
        kind="expense",
        amount_minor=verify.parse_amount_minor(email.llm["amount"]),
        merchant=email.llm["merchant"],
        occurred_on=date.fromisoformat(email.llm["occurred_on"]),
        account_last4=None,
        account_kind=None,
        reference_id=None,
        trusted=True,
        title=email.llm["title"],
        tags=tuple(email.llm["tags"]),
        counterparty=email.llm["merchant"],
        head_id=context.heads.get("fuel"),
        stage_reason="no_account",
        stage_reasons=("no_account", "low_confidence"),
    )
    outcome = await pipeline.book_parsed(db, user_id, record, parsed)
    row = await finance_service.get_transaction(db, user_id, outcome.transaction_id)
    if posted:
        row.status = "posted"
        candidate = (
            await db.execute(
                select(FinanceCaptureCandidate).where(
                    FinanceCaptureCandidate.transaction_id == row.id
                )
            )
        ).scalar_one()
        candidate.status = pipeline.AUTO_POSTED
        candidate.review_reasons = []
    await db.commit()
    return row.id


async def test_requeue_v2_gives_tolls_their_tag_travel_and_title_posted_or_waiting(db, sample_user):
    user_id = sample_user.id
    await _markers(db, user_id, "requeue-v1")
    waiting_id = await _legacy_toll(db, user_id, NO_VEHICLE, posted=False)
    waiting = await finance_service.get_transaction(db, user_id, waiting_id)
    assert waiting.review_question == "Is ₹20 to Medchal toll plaza yours?"
    # Other days, so the v0.3.9 matcher kept them as separate rows.
    far = _fastag(
        "fastag-far-13",
        FAR_FROM_AMOUNT.body.replace("14-11-2026", "13-11-2026"),
        occurred_on="2026-11-13",
        occurred_at_text="13-11-2026 10:22:05",
        vehicle="TG08BG5569",
    )
    posted_id = await _legacy_toll(db, user_id, far, posted=True)
    edited_email = _fastag(
        "fastag-edited",
        NO_VEHICLE.body.replace("14-11-2026 10:22:05", "12-11-2026 07:01:00"),
        occurred_on="2026-11-12",
        occurred_at_text="12-11-2026 07:01:00",
    )
    edited_id = await _legacy_toll(db, user_id, edited_email, posted=True)
    edited = await finance_service.get_transaction(db, user_id, edited_id)
    await finance_service.update_transaction(db, user_id, edited, {"title": "My toll"})
    await db.commit()

    await requeue.requeue_once(db, user_id)
    db.expire_all()
    travel = await finance_service.resolve_head(db, user_id, name="Travel", create=False)
    wallets = {a.name: a for a in await finance_service.list_accounts(db, user_id)}
    assert set(wallets) == {"ICICI FASTag", "ICICI FASTag TG08BG5569"}
    assert not any(wallet.discovered for wallet in wallets.values())

    waiting = await finance_service.get_transaction(db, user_id, waiting_id)
    assert waiting.status == "posted"  # it waited only on the account and its confidence
    assert waiting.account_id == wallets["ICICI FASTag"].id
    posted = await finance_service.get_transaction(db, user_id, posted_id)
    assert posted.status == "posted" and posted.amount_minor == 2000
    assert posted.account_id == wallets["ICICI FASTag TG08BG5569"].id
    for row in (waiting, posted):
        assert row.head_id == travel.id
        assert row.title == "Toll at Medchal toll plaza"
        assert row.tags == ["car", "toll"]
    # The owner's edit stands.
    edited = await finance_service.get_transaction(db, user_id, edited_id)
    assert edited.title == "My toll" and edited.account_id is None
    assert edited.head_id != travel.id

    assert await requeue.confirm_proven_accounts(db, user_id) == 0
    assert await requeue.requeue_existing(db, user_id) == 0
    assert await requeue.fix_tolls(db, user_id) == 0
    assert await requeue.drop_not_mine(db, user_id) == 0
    assert await requeue.requeue_v2(db, user_id) == 0  # idempotent


# --- a toll key stored before the 24-hour fix (#565 T4) ------------------------------


async def _legacy_time_keys(db, user_id):
    """Rewrite every toll key to the pre-fix form: the body's clock digits, no meridiem."""
    candidates = (
        (
            await db.execute(
                select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    keys = {}
    for candidate in candidates:
        if fastag.is_toll_key(candidate.reference_id):
            head, _, clock = candidate.reference_id.rpartition("T")
            hour = int(clock[:2])
            if hour > 12:  # a p.m. toll was keyed by its 12-hour digits
                candidate.reference_id = f"{head}T{hour - 12:02d}{clock[2:]}"
            keys[candidate.source_record_id] = candidate.reference_id
    await db.commit()
    return keys


def _timed(id, stated):
    email = _icici_2026(id, occurred_at_text=f"Dec 03, 2026 {stated}")
    return replace(email, body=email.body.replace("10:06:00 a.m", stated))


async def _toll_keys(db, user_id):
    return sorted(
        candidate.reference_id
        for candidate in (
            await db.execute(
                select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == user_id)
            )
        ).scalars()
        if fastag.is_toll_key(candidate.reference_id)
    )


async def test_a_repeat_alert_of_a_pm_toll_stored_before_the_fix_is_one_row(db, sample_user):
    user_id = sample_user.id
    first = _timed("t-first", "05:05:00 p.m")
    await _run(db, user_id, first, llm=corpus.RecordedLLM([first]), own=False)
    await _legacy_time_keys(db, user_id)
    assert await _toll_keys(db, user_id) == ["toll:TG08BG5569:2026-12-03T05:05:00"]

    assert await requeue.rekey_tolls(db, user_id) == 1
    await db.commit()
    assert await _toll_keys(db, user_id) == ["toll:TG08BG5569:2026-12-03T17:05:00"]

    repeat = _timed("t-repeat", "05:05:00 p.m")
    await _run(db, user_id, repeat, llm=corpus.RecordedLLM([repeat]), own=False)
    assert len(await _rows(db, user_id)) == 1


async def test_an_am_tolls_key_is_unchanged_and_a_second_pass_changes_nothing(db, sample_user):
    user_id = sample_user.id
    am, pm = _timed("t-am", "05:05:00 a.m"), _timed("t-pm", "05:05:00 p.m")
    await _run(db, user_id, am, pm, llm=corpus.RecordedLLM([am, pm]), own=False)
    await _legacy_time_keys(db, user_id)
    assert await requeue.rekey_tolls(db, user_id) == 1
    await db.commit()
    assert await _toll_keys(db, user_id) == [
        "toll:TG08BG5569:2026-12-03T05:05:00",
        "toll:TG08BG5569:2026-12-03T17:05:00",
    ]
    assert await requeue.rekey_tolls(db, user_id) == 0
    assert await requeue.requeue_v2(db, user_id) == 0
