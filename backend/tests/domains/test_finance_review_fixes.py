"""Review must-fixes on the real-data round (#354, v0.3.10).

Each case is the reviewer's own probe input (synthetic; digits and names fake):
a debit verb proves the direction, not the type; "using your card" is a charge
only in the charge sentence; a PIN code, a mall or a FASTag recharge is not a
toll; a toll's time comes from its own sentence; the requeue never makes two
rows each other's repeat, never posts past an owner's rule and never loses a
whole pass to one bad row.
"""

from datetime import date, datetime
from types import SimpleNamespace as N

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import fastag, own_money, requeue, verify
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceImportCursor
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _rows, _run
from tests.domains.test_finance_real_data_gaps import (
    DUKKA,
    LIFESTYLE,
    UPI_SMALL,
    _legacy,
    _llm,
    _own_hdfc,
    _toll,
)

HDFC = "hdfcbank.bank.in"
RECEIVED = datetime(2026, 11, 12)


def _assess(body, *, kind="bank_alert", last4=None, amount=None, **llm):
    import re

    amount = amount or re.search(r"(?:Rs\.|INR )[\d,]+\.\d\d", body).group(0)
    fields = {
        "kind": kind,
        "amount": amount,
        "direction": None,
        "transaction_type": "expense",
        "confidence": 0.5,
        "institution": "HDFC Bank",
        "account_last4": last4,
        **llm,
    }
    return verify.assess(
        EmailExtraction.model_validate(fields), body=body, dkim_domain=HDFC, received_at=RECEIVED
    )


async def _marker(db, user_id):
    db.add(
        FinanceImportCursor(
            user_id=user_id, source="flow-backfill", watermark=own_money.BACKFILL_VERSION
        )
    )
    await db.commit()


async def _candidate(db, transaction_id):
    return (
        (
            await db.execute(
                select(FinanceCaptureCandidate).where(
                    FinanceCaptureCandidate.transaction_id == transaction_id
                )
            )
        )
        .scalars()
        .first()
    )


# --- 1. A debit verb proves the direction, not the type ------------------------

OWN_XFER = (
    "INR 50,000.00 debited from A/c XX1234 on 12-11-26 by IMPS to A/c XX7788 IFSC "
    "SBIN0001234. Ref 612345678901"
)
BILLDESK = "Rs.25,000.00 debited from A/c XX1234 to BILLDESK*HDFCCARDS on 12-11-26"
LOAN_EMI = "Rs.15,000.00 debited from A/c XX1234 towards Loan EMI 445566 on 12-11-26"


@pytest.mark.parametrize("body", [OWN_XFER, BILLDESK, LOAN_EMI], ids=["imps", "billdesk", "emi"])
@pytest.mark.parametrize("model_type", ["expense", None])
def test_a_doubtful_bank_debit_still_waits_on_its_type(body, model_type):
    result = _assess(body, last4="1234", transaction_type=model_type)
    assert result.direction == "debit"
    assert result.action == verify.STAGE and verify.LOW_CONFIDENCE in result.reasons


def test_a_card_charge_the_model_called_spending_posts_whatever_its_doubt():
    assert _assess(LIFESTYLE.body, kind="card_alert", last4="2210").reasons == ()
    # The model did not say "expense": its doubt is about the type.
    untyped = _assess(LIFESTYLE.body, kind="card_alert", last4="2210", transaction_type=None)
    assert verify.LOW_CONFIDENCE in untyped.reasons


@pytest.mark.parametrize(
    "body",
    [
        "Thank you for using your HDFC Bank Debit Card ending 1234 for Rs.10,000.00 at HDFC ATM"
        " KORAMANGALA on 12-11-2026.",
        "Thank you for using your HDFC Bank Debit Card ending 1234 for Rs.640.00 at SWIGGY on"
        " 12-11-2026.",
        "Rs.5,000.00 cash withdrawal using your HDFC Bank Credit Card ending 2210 at ATM on"
        " 12-11-2026.",
    ],
)
def test_a_debit_card_or_cash_withdrawal_is_not_a_proven_card_charge(body):
    assert verify.LOW_CONFIDENCE in _assess(body, kind="card_alert", last4="1234").reasons


def _bank():
    return N(id="b1", kind="bank", last4="1234", institution="HDFC Bank", name="HDFC Bank")


def _card():
    return N(id="c1", kind="credit_card", last4="2210", institution="HDFC Bank", name="HDFC Card")


def _classify(payee):
    return own_money.classify(
        side="debit",
        account=_bank(),
        account_kind="bank",
        payees=[payee],
        body="",
        owner_name="Aasish Rampalli",
        owned=[_card(), _bank()],
    )


@pytest.mark.parametrize("payee", ["BILLDESK*HDFCCARDS", "HDFCCARDS"])
def test_a_card_biller_is_the_owners_card_bill(payee):
    flow = _classify(payee)
    assert flow is not None and flow.rule == "card_bill"
    assert flow.booking_type == "transfer" and flow.counter_account_id == "c1"


def test_an_unknown_issuers_card_biller_asks_which_card():
    flow = _classify("SBICARD PAYMENT")
    assert flow is not None and flow.stage_reason == own_money.CARD_UNKNOWN
    assert flow.issuer == "SBI Card"


def test_a_mutual_fund_mandate_is_an_investment():
    flow = _classify("NACH HDFC MF")
    assert flow is not None and flow.booking_type == "investment"


# --- 2. "Using your card" is a charge only in the charge sentence ---------------


def test_a_refund_to_a_card_is_money_in_whatever_the_footer_says():
    body = (
        "A refund of Rs.500.00 has been processed to your card ending 2210. Thank you for "
        "using your HDFC Bank Credit Card."
    )
    result = _assess(body, kind="card_alert", last4="2210", transaction_type=None)
    assert result.direction == "credit" and result.booking_type == "refund"


def test_a_payment_received_footer_is_not_a_charge():
    body = (
        "Payment of Rs.25,000.00 received towards your HDFC Bank Credit Card ending 2210. "
        "Thank you for using your card."
    )
    result = _assess(body, kind="card_alert", last4="2210", transaction_type=None)
    assert result.direction != "debit"


def test_the_charge_sentence_still_proves_a_card_spend():
    result = _assess(LIFESTYLE.body, kind="card_alert", last4="2210", transaction_type=None)
    assert result.direction == "debit"


# --- 3. Not every plaza, parking or PIN code is a toll -------------------------

NOT_TOLLS = {
    "mall_pin": "Thank you for using your HDFC Bank Credit Card ending 2210 for Rs.1,200.00 at "
    "PHOENIX PLAZA on 12-11-2026. HDFC Bank, Phoenix Mills, Mumbai MH 400013",
    "parking_pin": "Rs.100.00 debited from A/c XX1234 at CITY PARKING on 12-11-26 14:02. Branch: "
    "Koramangala, Bengaluru KA 560034",
    "recharge": "Rs.1,000.00 debited from your A/c XX1234 for FASTag recharge of vehicle "
    "TG08BG5569. Enjoy seamless travel across toll plazas.",
    "recharge2": "Your ICICI Bank FASTag TG08BG5569 has been recharged with Rs.500.00. Use it for "
    "toll payment at plazas.",
    "toll_rev": "Toll Reversal: Rs.45.00 for toll transaction at DukkavanipalemTollPlaza for "
    "TG08BG5569 on 10-11-2026.",
    "hotel": "Thank you for using your card ending 2210 for Rs.9,000.00 at THE PLAZA HOTEL DL "
    "110001 on 12-11-2026",
    "marketing": "Rs.250.00 debited from A/c XX1234 at CAFE COFFEE DAY on 12-11-26. Get a FASTag "
    "for TG08BG5569 and skip the queue at toll plazas.",
}


@pytest.mark.parametrize("body", NOT_TOLLS.values(), ids=NOT_TOLLS.keys())
def test_these_are_not_tolls(body):
    # The model does not call any of these a FASTag toll, so code books none.
    result = _assess(body, last4="1234" if "XX1234" in body else None)
    assert "toll_key" not in result.extras and result.account_kind != "wallet"


def test_a_recharge_the_model_called_a_transfer_stays_a_transfer():
    result = _assess(NOT_TOLLS["recharge"], last4="1234", transaction_type="transfer")
    assert result.booking_type == "transfer" and result.account_kind == "bank"


def test_a_vehicle_number_needs_its_series():
    assert fastag.verified_vehicle("TG08BG5569", DUKKA.body) == "TG08BG5569"
    cued = "Toll transaction of Rs.60.00 at Pullur toll plaza for vehicle DL 03 1234 on 1-11-26"
    assert fastag.verified_vehicle("DL031234", cued) is None  # a PIN-like number is no plate


def test_a_plate_only_inside_a_upi_handle_is_not_the_vehicle():
    body = "Toll at Kokapet. To recharge, pay netc.MH01ES1234@icici. Linked to TG08BG5569."
    assert fastag.verified_vehicle("MH01ES1234", body) is None
    assert fastag.verified_vehicle("TG08BG5569", body) == "TG08BG5569"
    assert fastag.verified_vehicle("MH01ES1234", body + " Also MH01ES1234 here.") == "MH01ES1234"


# --- 4. A toll's time is the one its own alert states --------------------------

BOILER = (
    "Rs.45.00 deducted at Dukkavanipalem toll plaza for TG08BG5569 on 10-11-2026. "
    "Call us 09:00 to 18:00."
)


def test_a_time_the_body_does_not_state_is_never_a_tolls_time():
    # No time from the model: a footer's "Call us 09:00" is not the toll's time.
    assert fastag.time_in(BOILER, None) is None
    assert fastag.Toll("TG08BG5569", "5569", None, None, None).key(date(2026, 11, 10)) is None


def test_the_time_the_model_read_counts_when_the_email_states_it():
    assert fastag.time_in(BOILER, "10-11-2026 14:23") is None  # not in the body
    timed = BOILER.replace("on 10-11-2026.", "on 10-11-2026 14:23.")
    assert fastag.time_in(timed, "10-11-2026 14:23") == "14:23"


def _boiler(n, plaza="Dukkavanipalem"):
    return _toll(
        f"icici-fastag-boiler-{n}",
        f"ICICI Bank FASTag: deducted ({n})",
        BOILER.replace("Dukkavanipalem", plaza),
        datetime(2026, 11, 10, 4 + n, 0),
        amount="Rs.45.00",
        merchant=f"{plaza} toll plaza",
        occurred_on="2026-11-10",
    )


async def test_tolls_with_no_key_ask_instead_of_merging(db, sample_user):
    first, second = _boiler(1), _boiler(2)
    report = await _run(db, sample_user.id, first, second, llm=_llm(first, second))
    # The tag is the owner's (the issuer charged it), so the first posts; the
    # second is never silently merged: it asks whether it is a repeat.
    assert report.by_status == {"posted": 1, "staged": 1}
    rows = await _rows(db, sample_user.id)
    assert len(rows) == 2
    reasons = [(await _candidate(db, row.id)).review_reasons or [] for row in rows]
    assert sum("possible_duplicate" in r for r in reasons) == 1


async def test_keyless_tolls_at_different_plazas_are_not_repeats(db, sample_user):
    first, second = _boiler(1), _boiler(2, plaza="Chillakallu")
    await _run(db, sample_user.id, first, second, llm=_llm(first, second))
    rows = await _rows(db, sample_user.id)
    assert len(rows) == 2
    for row in rows:
        assert "possible_duplicate" not in ((await _candidate(db, row.id)).review_reasons or [])


# --- 5. Two rows are never each other's repeat ---------------------------------


def _second_lifestyle():
    return corpus.Email(
        **{
            **LIFESTYLE.__dict__,
            "id": "hdfc-cc-lifestyle-2",
            "subject": "Alert : Update on your HDFC Bank Credit Card (Lifestyle) again",
            "received": datetime(2026, 11, 12, 12, 45),
            "body": LIFESTYLE.body.replace("LIFE STYLE INTERNATION", "SHOPPERS STOP"),
            "llm": {**LIFESTYLE.llm, "merchant": "SHOPPERS STOP", "title": "Shoppers"},
        }
    )


async def test_the_requeue_asks_only_the_later_row_and_one_original_survives(db, sample_user):
    uid = sample_user.id
    await _marker(db, uid)
    await _own_hdfc(db, uid, ("2210", "credit_card"))
    a = await _legacy(db, uid, LIFESTYLE, reasons=["low_confidence"])
    b = await _legacy(
        db, uid, _second_lifestyle(), reasons=["possible_duplicate", "low_confidence"]
    )
    (card,) = await finance_service.list_accounts(db, uid)
    for rid in (a, b):
        row = await finance_service.get_transaction(db, uid, rid)
        row.account_id = card.id
        (await _candidate(db, rid)).account_id = card.id
    await db.commit()
    await requeue.requeue_once(db, uid)
    db.expire_all()
    first = await finance_service.get_transaction(db, uid, a)
    later = await finance_service.get_transaction(db, uid, b)
    assert "possible_duplicate" not in ((await _candidate(db, a)).review_reasons or [])
    assert (await _candidate(db, b)).review_reasons[0] == "possible_duplicate"
    with pytest.raises(ValueError):
        await finance_service.update_transaction(db, uid, first, {"duplicate_answer": "same"})
    await finance_service.update_transaction(db, uid, later, {"duplicate_answer": "same"})
    assert len(await _rows(db, uid)) == 1


async def test_a_repeat_answer_is_refused_once_its_original_is_gone(db, sample_user):
    uid = sample_user.id
    await _own_hdfc(db, uid, ("2210", "credit_card"))
    await _run(db, uid, LIFESTYLE, _second_lifestyle(), llm=_llm(LIFESTYLE, _second_lifestyle()))
    rows = await _rows(db, uid)
    waiting = next(row for row in rows if row.status == "needs_review")
    original = next(row for row in rows if row.id != waiting.id)
    await finance_service.soft_delete_transaction(db, original)
    with pytest.raises(ValueError, match="repeat"):
        await finance_service.update_transaction(db, uid, waiting, {"duplicate_answer": "same"})
    assert waiting.deleted_at is None


# --- 6. The requeue keeps type doubts the row's type raises --------------------


async def test_the_requeue_never_posts_a_type_the_evidence_contradicts(db, sample_user):
    uid = sample_user.id
    await _marker(db, uid)
    await _own_hdfc(db, uid, ("9556", "bank"))
    row_id = await _legacy(db, uid, UPI_SMALL, reasons=["low_confidence"], kind="income")
    await requeue.requeue_once(db, uid)
    row = await finance_service.get_transaction(db, uid, row_id)
    assert row.status == "needs_review" and row.direction == "income"
    assert "type_conflict" in (await _candidate(db, row_id)).review_reasons


async def test_the_requeue_leaves_a_row_the_owners_rule_retypes(db, sample_user):
    uid = sample_user.id
    await _marker(db, uid)
    await finance_service.create_payee_rule(
        db, uid, {"match_key": "RAMU TEA", "direction": "transfer"}
    )
    await db.commit()
    row_id = await _legacy(db, uid, UPI_SMALL, reasons=["low_confidence", "no_account"])
    await requeue.requeue_once(db, uid)
    row = await finance_service.get_transaction(db, uid, row_id)
    assert row.status == "needs_review" and row.direction == "expense"
    # Nothing changed, so nothing was discovered for it either.
    assert await finance_service.list_accounts(db, uid) == []


# --- Should-fix -----------------------------------------------------------------


async def test_one_bad_row_never_costs_the_owners_requeue(db, sample_user, monkeypatch):
    uid = sample_user.id
    await _marker(db, uid)
    await _own_hdfc(db, uid, ("2210", "credit_card"))
    bad = await _legacy(db, uid, LIFESTYLE, reasons=["low_confidence"])
    other_toll = corpus.Email(**{**DUKKA.__dict__, "llm": {**DUKKA.llm, "account_last4": None}})
    good = await _legacy(db, uid, other_toll, reasons=["no_account"])
    real = requeue._reassess

    async def flaky(db_, user_id, row, *args, **kwargs):
        if row.id == bad:
            raise RuntimeError("bad row")
        return await real(db_, user_id, row, *args, **kwargs)

    monkeypatch.setattr(requeue, "_reassess", flaky)
    await requeue.requeue_once(db, uid)
    row = await finance_service.get_transaction(db, uid, good)
    assert row.status == "posted" and row.account_id is not None  # the tag the issuer charged
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(FinanceImportCursor.source == "capture-requeue")
        )
    ).scalar_one()
    assert marker.watermark == requeue.REQUEUE_VERSION


async def test_answering_which_account_never_posts_past_a_repeat_question(db, sample_user):
    uid = sample_user.id
    await _own_hdfc(db, uid, ("9556", "bank"))
    row_id = await _legacy(db, uid, UPI_SMALL, reasons=["no_account", "possible_duplicate"])
    row = await finance_service.get_transaction(db, uid, row_id)
    (bank,) = await finance_service.list_accounts(db, uid)
    await finance_service.update_transaction(
        db, uid, row, {"account_id": bank.id, "status": "posted"}
    )
    assert row.status == "needs_review" and row.account_id == bank.id
    assert row.review_question.endswith("— a separate payment?")


async def test_an_unknown_account_answer_leaves_the_question_untouched(db, sample_user):
    uid = sample_user.id
    await _own_hdfc(db, uid, ("9556", "bank"))
    row_id = await _legacy(db, uid, UPI_SMALL, reasons=["no_account", "possible_duplicate"])
    row = await finance_service.get_transaction(db, uid, row_id)
    with pytest.raises(ValueError):
        await finance_service.update_transaction(
            db, uid, row, {"account_id": "not-an-account", "status": "posted"}
        )
    candidate = await _candidate(db, row_id)
    assert candidate.review_reasons == ["no_account", "possible_duplicate"]
    assert candidate.account_id != "not-an-account"


def test_a_credits_payer_account_is_never_the_owners():
    assert (
        verify.own_last4(
            "Rs.500.00 credited to A/c XX1234 from account 5678 by IMPS", direction="credit"
        )
        == "1234"
    )
    assert (
        verify.own_last4(
            "Rs.500.00 received in your account from RAHUL a/c 5678", direction="credit"
        )
        is None
    )


async def test_two_vehicles_ending_alike_are_two_fastags(db, sample_user):
    other = _toll(
        "icici-fastag-other-vehicle",
        "ICICI Bank FASTag: toll for the other car",
        DUKKA.body.replace("TG08BG5569", "AP31CD5569").replace("845512345678", "845512345600"),
        datetime(2026, 11, 10, 10, 0),
        amount="Rs.45.00",
        merchant="DukkavanipalemTollPlaza",
        occurred_on="2026-11-10",
        occurred_at_text="10-11-2026 14:23:11",
        reference_id="845512345600",
        vehicle="AP31CD5569",
    )
    await _run(db, sample_user.id, DUKKA, other, llm=_llm(DUKKA, other))
    wallets = await finance_service.list_accounts(db, sample_user.id)
    assert len(wallets) == 2 and {w.last4 for w in wallets} == {"5569"}
    assert len({row.account_id for row in await _rows(db, sample_user.id)}) == 2


async def test_the_requeue_pairs_the_two_legs_of_a_move(db, sample_user):
    from tests.domains.test_finance_own_money import OWNER, SELF_CREDIT, SELF_DEBIT

    uid = sample_user.id
    sample_user.name = OWNER
    await _marker(db, uid)
    await _own_hdfc(db, uid, ("9556", "bank"))
    await finance_service.create_account(
        db,
        uid,
        {
            "name": "India Post Payments Bank",
            "kind": "bank",
            "institution": "India Post Payments Bank",
            "last4": "1002",
        },
    )
    await db.commit()
    debit = await _legacy(db, uid, SELF_DEBIT, reasons=["low_confidence", "no_account"])
    await _legacy(db, uid, SELF_CREDIT, reasons=["low_confidence", "no_account"], kind="income")
    await requeue.requeue_once(db, uid)
    db.expire_all()
    rows = [row for row in await _rows(db, uid)]
    assert len(rows) == 1 and rows[0].id == debit
    assert rows[0].direction == "transfer" and rows[0].counter_account_id is not None
    assert rows[0].status == "posted"
    assert (await db.get(FinanceTransaction, debit)).deleted_at is None


# --- requeue-v5: a plain debit is spending, people included ---------------------


async def test_requeue_v5_posts_a_waiting_person_debit_and_leaves_an_edited_one(db, sample_user):
    from tests.domains.test_finance_payee_history import _qr_email

    uid = sample_user.id
    await _marker(db, uid)
    await _own_hdfc(db, uid, ("4321", "bank"))
    question = "₹231 to ASHA RAO — spending, family or money moved?"
    waiting = await _legacy(
        db,
        uid,
        _qr_email(1, "asha.rao@okhdfcbank", "ASHA RAO"),
        reasons=["type_unclear"],
        question=question,
    )
    edited = await _legacy(
        db,
        uid,
        _qr_email(2, "ravi.k@okhdfcbank", "RAVI K"),
        reasons=["type_unclear"],
        question=question,
    )
    row = await finance_service.get_transaction(db, uid, edited)
    await finance_service.update_transaction(db, uid, row, {"title": "Mine"})
    await db.commit()
    assert (await finance_service.get_transaction(db, uid, waiting)).status == "needs_review"

    await requeue.requeue_once(db, uid)
    db.expire_all()
    posted = await finance_service.get_transaction(db, uid, waiting)
    assert posted.status == "posted" and posted.direction == "expense"
    untouched = await finance_service.get_transaction(db, uid, edited)
    assert untouched.title == "Mine" and untouched.status == "needs_review"
