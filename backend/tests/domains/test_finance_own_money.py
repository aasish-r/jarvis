"""Own money (#355): self-transfers, card-bill payments and investments, end to end.

SYNTHETIC fixtures, modelled on the owner's real senders and narrations (HDFC Bank
••9556, India Post Payments Bank ••1002, ICICI credit card ••8003, Utkarsh
SuperCard ••0618; CRED, Indian Clearing Corp SIP mandates, Vested, CoinDCX,
Zerodha payouts). Names, digits and references are fakes. Each case stores the
mail as the Gmail sync does, runs the extraction pass with the model stubbed by a
recorded answer, and asserts what the ledger and the month read show.
"""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import own_money, pipeline, processor, requeue, verify
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import FinanceImportCursor
from app.domains.finance.models import FinanceTransaction
from tests.domains import finance_email_corpus as corpus
from tests.domains import test_finance_real_data_gaps as gaps
from tests.domains.test_finance_email_pipeline import _rows, _store

OWNER = "Aasish Rampalli"
HDFC = "hdfcbank.bank.in"


def _hdfc(id, subject, body, received, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
        subject=subject,
        dkim=HDFC,
        received=received,
        body=body,
        llm=corpus._alert(institution="HDFC Bank", account_last4="9556", **llm),
    )


SELF_DEBIT = _hdfc(
    "hdfc-imps-self",
    "Debit alert: IMPS from your HDFC Bank A/c",
    "Dear Customer, Rs.50,000.00 has been debited from account **9556 towards IMPS to "
    "AASISH RAMPALLI on 14-11-26. IMPS ref 631812345678.",
    datetime(2026, 11, 14, 5, 0),
    kind="bank_alert",
    amount="Rs.50,000.00",
    counterparty="AASISH RAMPALLI",
    occurred_on="2026-11-14",
    reference_id="631812345678",
    title="IMPS to Aasish Rampalli",
)

SELF_CREDIT = corpus.Email(
    id="ippb-imps-self",
    sender="India Post Payments Bank <noreply@ippbonline.com>",
    subject="IPPB: Credit alert for your account",
    dkim="ippbonline.com",
    received=datetime(2026, 11, 14, 5, 2),
    body=(
        "Dear Customer, Your account XXXXXX1002 is credited by Rs. 50,000.00 on 14-11-2026 "
        "through IMPS ref 631812345678 from AASISH RAMPALLI. - IPPB"
    ),
    llm=corpus._alert(
        kind="bank_alert",
        direction="credit",
        transaction_type="income",
        amount="Rs. 50,000.00",
        account_last4="1002",
        institution="India Post Payments Bank",
        counterparty="AASISH RAMPALLI",
        occurred_on="2026-11-14",
        title="Money from Aasish Rampalli",
        confidence=0.85,
    ),
)

STRANGER_DEBIT = _hdfc(
    "hdfc-imps-stranger",
    "Debit alert: IMPS to a payee",
    "Dear Customer, Rs.50,000.00 has been debited from account **9556 towards IMPS to "
    "AASISH KUMAR on 12-11-26.",
    datetime(2026, 11, 12, 5, 0),
    kind="bank_alert",
    amount="Rs.50,000.00",
    counterparty="AASISH KUMAR",
    occurred_on="2026-11-12",
    title="IMPS to Aasish Kumar",
)

SELF_UNPAIRED_DEBIT = _hdfc(
    "hdfc-upi-self-r",
    "You have done a UPI txn to AASISH R",
    "Dear Customer, Rs.20,000.00 has been debited from account **9556 to VPA "
    "aasish.r@okicici AASISH R on 10-11-26.",
    datetime(2026, 11, 10, 5, 0),
    kind="upi_alert",
    amount="Rs.20,000.00",
    counterparty="AASISH R",
    occurred_on="2026-11-10",
    title="UPI to Aasish R",
)

CARD_BILL_NEFT = _hdfc(
    "hdfc-neft-icici-card",
    "Debit alert: NEFT from your HDFC Bank A/c",
    "Dear Customer, Rs.15,000.00 has been debited from account **9556 towards NEFT to ICICI "
    "BANK CREDIT CARD XXXXXXXXXXXX8003 on 10-11-26.",
    datetime(2026, 11, 10, 6, 0),
    kind="bank_alert",
    amount="Rs.15,000.00",
    counterparty="ICICI BANK CREDIT CARD XXXXXXXXXXXX8003",
    occurred_on="2026-11-10",
    title="ICICI credit card payment",
)

ICICI_PAYMENT_RECEIVED = corpus.Email(
    id="icici-cc-payment-received",
    sender="ICICI Bank <credit_cards@icici.bank.in>",
    subject="Payment received on your ICICI Bank Credit Card",
    dkim="icici.bank.in",
    received=datetime(2026, 11, 11, 4, 0),
    body=(
        "Dear Customer, Payment of INR 15,000.00 has been received on your ICICI Bank Credit "
        "Card Account XX8003 on 11-Nov-2026. Thank you for banking with us."
    ),
    llm=corpus._alert(
        kind="card_alert",
        direction="credit",
        transaction_type="refund",  # the model misreads a bill payment as a refund
        amount="INR 15,000.00",
        account_last4="8003",
        institution="ICICI Bank",
        occurred_on="2026-11-11",
        title="Card payment received",
        confidence=0.85,
    ),
)

CRED_DEBIT = _hdfc(
    "hdfc-upi-cred",
    "You have done a UPI txn to CRED",
    "Dear Customer, Rs.12,000.00 has been debited from account **9556 to VPA "
    "cred.club@axisb CRED Club on 08-11-26. Your UPI transaction reference number is "
    "631299887766.",
    datetime(2026, 11, 8, 5, 0),
    kind="upi_alert",
    amount="Rs.12,000.00",
    counterparty="CRED Club",
    occurred_on="2026-11-08",
    reference_id="631299887766",
    title="CRED payment",
)

UTKARSH_PAYMENT_RECEIVED = corpus.Email(
    id="utkarsh-supercard-payment",
    sender="Utkarsh Small Finance Bank <alerts@utkarsh.bank.in>",
    subject="Payment received for your Utkarsh SuperCard",
    dkim="utkarsh.bank.in",
    received=datetime(2026, 11, 9, 4, 0),
    body=(
        "Dear Customer, we have received your payment of Rs.12,000.00 towards your Utkarsh "
        "SuperCard XX0618 on 09-11-2026."
    ),
    llm=corpus._alert(
        kind="card_alert",
        direction="credit",
        transaction_type="transfer",
        amount="Rs.12,000.00",
        account_last4="0618",
        institution="Utkarsh Small Finance Bank",
        occurred_on="2026-11-09",
        title="SuperCard payment received",
    ),
)

UNKNOWN_CARD_DEBIT = _hdfc(
    "hdfc-billpay-utkarsh",
    "Debit alert: BillPay from your HDFC Bank A/c",
    "Dear Customer, Rs.12,000.00 has been debited from account **9556 towards BILLPAY "
    "UTKARSH SMALL FINANCE BANK CREDIT CARD on 08-11-26.",
    datetime(2026, 11, 8, 6, 0),
    kind="bank_alert",
    amount="Rs.12,000.00",
    counterparty="UTKARSH SMALL FINANCE BANK CREDIT CARD",
    occurred_on="2026-11-08",
    title="Utkarsh card bill",
)

SIP_MANDATE = _hdfc(
    "hdfc-ach-iccl",
    "Debit alert: ACH mandate on your HDFC Bank A/c",
    "Dear Customer, Rs.5,000.00 has been debited from account **9556 towards ACH D- INDIAN "
    "CLEARING CORP-SIP4471209 on 05-11-26.",
    datetime(2026, 11, 5, 4, 30),
    kind="bank_alert",
    amount="Rs.5,000.00",
    counterparty="ACH D- INDIAN CLEARING CORP",
    occurred_on="2026-11-05",
    title="SIP debit",
    confidence=0.8,
)

VESTED_DEBIT = _hdfc(
    "hdfc-neft-vested",
    "Debit alert: NEFT to VESTED FINANCE",
    "Dear Customer, Rs.43,210.00 has been debited from account **9556 towards NEFT to "
    "VESTED FINANCE INC on 07-11-26.",
    datetime(2026, 11, 7, 4, 0),
    kind="bank_alert",
    amount="Rs.43,210.00",
    counterparty="VESTED FINANCE INC",
    occurred_on="2026-11-07",
    title="Vested deposit",
)

COINDCX_DEBIT = _hdfc(
    "hdfc-upi-coindcx",
    "You have done a UPI txn to NEBLIO TECHNOLOGIES",
    "Dear Customer, Rs.5,000.00 has been debited from account **9556 to VPA coindcx@yesbank "
    "NEBLIO TECHNOLOGIES PRIVATE LIMITED on 06-11-26.",
    datetime(2026, 11, 6, 10, 0),
    kind="upi_alert",
    amount="Rs.5,000.00",
    counterparty="NEBLIO TECHNOLOGIES PRIVATE LIMITED",
    occurred_on="2026-11-06",
    title="CoinDCX",
)

ZERODHA_PAYOUT = _hdfc(
    "hdfc-neft-zerodha-payout",
    "Credit alert: NEFT to your HDFC Bank A/c",
    "Dear Customer, Rs.25,000.00 has been credited to your account **9556 on 13-11-26 by "
    "NEFT from ZERODHA BROKING LTD.",
    datetime(2026, 11, 13, 6, 0),
    kind="bank_alert",
    direction="credit",
    transaction_type="income",
    amount="Rs.25,000.00",
    counterparty="ZERODHA BROKING LTD",
    occurred_on="2026-11-13",
    title="Zerodha payout",
)

TAG_RECHARGE_DEBIT = _hdfc(
    "hdfc-fastag-recharge",
    "Debit alert: FASTag recharge from your HDFC Bank A/c",
    "Dear Customer, Rs.1,000.00 has been debited from account **9556 for FASTag recharge "
    "of vehicle TG08BG5569 on 09-11-26. UPI ref 631899990001.",
    datetime(2026, 11, 9, 6, 0),
    kind="bank_alert",
    amount="Rs.1,000.00",
    merchant="FASTag recharge",
    occurred_on="2026-11-09",
    reference_id="631899990001",
    title="FASTag recharge",
)

TAG_RECHARGED = corpus.Email(
    id="icici-fastag-recharged",
    sender="ICICI Bank FASTag <fastag@icici.bank.in>",
    subject="ICICI Bank FASTag: recharge successful",
    dkim="icici.bank.in",
    received=datetime(2026, 11, 9, 6, 5),
    body=(
        "Dear Customer, your ICICI Bank FASTag TG08BG5569 has been recharged with "
        "Rs.1,000.00 on 09-11-2026. Available balance in your FASTag wallet is Rs.2,234.50."
    ),
    llm=corpus._alert(
        kind="bank_alert",
        direction="credit",
        transaction_type="income",
        amount="Rs.1,000.00",
        institution="ICICI Bank",
        account_last4=None,
        occurred_on="2026-11-09",
        title="FASTag recharge",
        fastag="recharge",
        vehicle="TG08BG5569",
    ),
)

EMAILS = (
    TAG_RECHARGE_DEBIT,
    TAG_RECHARGED,
    corpus.UTKARSH_FASTAG,
    gaps.DUKKA,
    gaps.CHILLAKALLU,
    SELF_DEBIT,
    SELF_CREDIT,
    STRANGER_DEBIT,
    SELF_UNPAIRED_DEBIT,
    CARD_BILL_NEFT,
    ICICI_PAYMENT_RECEIVED,
    CRED_DEBIT,
    UTKARSH_PAYMENT_RECEIVED,
    UNKNOWN_CARD_DEBIT,
    SIP_MANDATE,
    VESTED_DEBIT,
    COINDCX_DEBIT,
    ZERODHA_PAYOUT,
    corpus.VESTED_BUY,
)


@pytest.fixture
async def owner(db, sample_user):
    sample_user.name = OWNER
    await db.flush()
    return sample_user


async def _accounts(db, user_id, *, utkarsh=True, tag=False) -> dict[str, str]:
    specs = [
        ("hdfc", "HDFC Bank", "bank", "HDFC Bank", "9556"),
        ("ippb", "India Post", "bank", "India Post Payments Bank", "1002"),
        ("icici", "ICICI Bank Credit Card", "credit_card", "ICICI Bank", "8003"),
    ]
    if utkarsh:
        specs.append(
            ("utkarsh", "Utkarsh SuperCard", "credit_card", "Utkarsh Small Finance Bank", "0618")
        )
    if tag:
        specs.append(("tag", "ICICI FASTag TG08BG5569", "wallet", "ICICI Bank", "5569"))
    ids = {}
    for key, name, kind, institution, last4 in specs:
        account = await finance_service.create_account(
            db, user_id, {"name": name, "kind": kind, "institution": institution, "last4": last4}
        )
        ids[key] = account.id
    await db.commit()
    return ids


async def _pass(db, user_id, *emails):
    await _store(db, user_id, *emails)
    return await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(EMAILS))


async def _month(db, user_id):
    return await finance_service.month_cash_flow(db, user_id, month="2026-11")


async def _evidence(db, user_id, row):
    return await finance_service.transaction_evidence(db, user_id, row)


def test_fixture_subjects_are_unique():
    subjects = [email.subject for email in EMAILS]
    assert len(set(subjects)) == len(subjects)


# --- Own-account pairing ------------------------------------------------------


@pytest.mark.parametrize("order", ["debit_first", "credit_first", "one_pass"])
async def test_a_self_transfer_is_one_row_whichever_leg_arrives_first(db, owner, order):
    ids = await _accounts(db, owner.id)
    if order == "debit_first":
        await _pass(db, owner.id, SELF_DEBIT)
        (waiting,) = await _rows(db, owner.id)
        assert waiting.status == "needs_review" and waiting.direction == "transfer"
        report = await _pass(db, owner.id, SELF_CREDIT)
        assert report.by_status == {"merged": 1}
    elif order == "credit_first":
        await _pass(db, owner.id, SELF_CREDIT)
        (waiting,) = await _rows(db, owner.id)
        assert waiting.direction == "transfer" and waiting.status == "needs_review"
        assert waiting.review_question == (
            "₹50,000 from AASISH RAMPALLI — moved from your own account?"
        )
        report = await _pass(db, owner.id, SELF_DEBIT)
        assert report.by_status == {"posted": 1}
    else:
        await _pass(db, owner.id, SELF_DEBIT, SELF_CREDIT)

    (row,) = await _rows(db, owner.id)
    # The debit row is the one kept, pointing at the other own account.
    assert row.external_ref == SELF_DEBIT.id
    assert row.direction == "transfer" and row.status == "posted"
    assert (row.account_id, row.counter_account_id) == (ids["hdfc"], ids["ippb"])
    assert row.user_edited is False
    assert len(await _evidence(db, owner.id, row)) == 2
    month = await _month(db, owner.id)
    assert month.moved_minor == 5_000_000  # counted once
    assert month.spent_minor == 0 and month.income_minor == 0
    assert month.needs_review_count == 0


async def test_re_sync_and_re_running_the_rules_change_nothing(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, SELF_DEBIT, SELF_CREDIT, CRED_DEBIT, UTKARSH_PAYMENT_RECEIVED)
    before = [
        (r.id, r.direction, r.status, r.counter_account_id) for r in await _rows(db, owner.id)
    ]
    report = await _pass(db, owner.id, SELF_DEBIT, SELF_CREDIT, CRED_DEBIT)  # Gmail re-delivers
    assert report.processed == 0
    assert await own_money.reclassify_existing(db, owner.id) == 0
    await db.commit()
    after = [(r.id, r.direction, r.status, r.counter_account_id) for r in await _rows(db, owner.id)]
    assert after == before and len(after) == 2
    assert (await _month(db, owner.id)).moved_minor == 5_000_000 + 1_200_000


# --- Card bills ---------------------------------------------------------------


async def test_a_card_bill_by_neft_is_a_transfer_to_that_card_and_pairs(db, owner):
    ids = await _accounts(db, owner.id)
    await _pass(db, owner.id, CARD_BILL_NEFT)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer" and row.status == "posted"
    assert row.counter_account_id == ids["icici"]

    # The card's own "payment received" (misread as a refund) is the other leg.
    report = await _pass(db, owner.id, ICICI_PAYMENT_RECEIVED)
    assert report.by_status == {"merged": 1}
    (row,) = await _rows(db, owner.id)
    assert row.external_ref == CARD_BILL_NEFT.id
    month = await _month(db, owner.id)
    assert month.moved_minor == 1_500_000 and month.spent_minor == 0


async def test_a_card_bill_through_cred_pairs_with_the_cards_payment_alert(db, owner):
    ids = await _accounts(db, owner.id)
    await _pass(db, owner.id, CRED_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer" and row.status == "posted"
    assert row.counter_account_id is None  # CRED does not say which card yet

    await _pass(db, owner.id, UTKARSH_PAYMENT_RECEIVED)
    (row,) = await _rows(db, owner.id)
    assert row.counter_account_id == ids["utkarsh"]
    assert (await _month(db, owner.id)).moved_minor == 1_200_000


async def test_a_bill_to_a_card_jarvis_does_not_know_asks_then_pairs(db, owner):
    await _accounts(db, owner.id, utkarsh=False)
    await _pass(db, owner.id, UNKNOWN_CARD_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.status == "needs_review" and row.direction == "transfer"
    assert row.review_question == "Paying your Utkarsh Small Finance Bank card? ₹12,000"
    assert [option["label"] for option in row.review_options] == ["Yes, my card", "No, a payment"]

    # The card's alert discovers the card; the move pairs and answers the question.
    await _pass(db, owner.id, UTKARSH_PAYMENT_RECEIVED)
    (row,) = await _rows(db, owner.id)
    assert row.external_ref == UNKNOWN_CARD_DEBIT.id
    assert row.status == "posted" and row.counter_account_id is not None
    card = await finance_service.get_account(db, owner.id, row.counter_account_id)
    assert (card.kind, card.last4) == ("credit_card", "0618")
    assert (await _month(db, owner.id)).moved_minor == 1_200_000


# --- Wallet loads ---------------------------------------------------------------


async def test_a_fastag_recharge_moves_money_into_the_tag_and_only_tolls_are_spent(db, owner):
    ids = await _accounts(db, owner.id)
    # The tolls make the tag's wallet; the card recharge then pays into it.
    await _pass(db, owner.id, gaps.DUKKA, gaps.CHILLAKALLU)
    (tag,) = [a for a in await finance_service.list_accounts(db, owner.id) if a.kind == "wallet"]
    await _pass(db, owner.id, corpus.UTKARSH_FASTAG)
    rows = {row.external_ref: row for row in await _rows(db, owner.id)}
    load = rows[corpus.UTKARSH_FASTAG.id]
    assert load.direction == "transfer" and load.status == "posted"
    assert (load.account_id, load.counter_account_id) == (ids["utkarsh"], tag.id)
    month = await _month(db, owner.id)
    assert month.spent_minor == 4_500 + 10_500  # the tolls, once
    assert month.moved_minor == 452_200


@pytest.mark.parametrize("order", ["debit_first", "credit_first"])
async def test_a_recharge_pairs_with_the_tags_own_recharged_alert(db, owner, order):
    ids = await _accounts(db, owner.id, tag=True)
    first, second = (TAG_RECHARGE_DEBIT, TAG_RECHARGED)
    if order == "credit_first":
        first, second = second, first
    await _pass(db, owner.id, first)
    await _pass(db, owner.id, second)
    (row,) = await _rows(db, owner.id)
    assert row.external_ref == TAG_RECHARGE_DEBIT.id
    assert (row.account_id, row.counter_account_id) == (ids["hdfc"], ids["tag"])
    assert row.direction == "transfer" and row.status == "posted"
    assert len(await _evidence(db, owner.id, row)) == 2
    month = await _month(db, owner.id)
    assert month.moved_minor == 100_000 and month.spent_minor == 0 and month.income_minor == 0
    assert month.needs_review_count == 0


async def test_without_a_tag_jarvis_tracks_a_recharge_stays_spending(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, corpus.UTKARSH_FASTAG)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense"
    assert (await _month(db, owner.id)).spent_minor == 452_200


async def test_a_recharge_after_the_tag_is_not_mine_stays_spending(db, owner):
    ids = await _accounts(db, owner.id, tag=True)
    tag = await finance_service.get_account(db, owner.id, ids["tag"])
    await finance_service.update_account(db, owner.id, tag, {"is_archived": True})
    await db.commit()
    await _pass(db, owner.id, corpus.UTKARSH_FASTAG)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense"


async def test_recharges_booked_as_spending_before_v2_are_moved_once(db, owner, monkeypatch):
    ids = await _accounts(db, owner.id, tag=True)
    db.add(
        FinanceImportCursor(
            user_id=owner.id, source=own_money.BACKFILL_SOURCE, watermark="own-money-v1"
        )
    )
    await db.commit()

    async def before_v2(db, user_id, record, parsed, **_):
        return await pipeline.book_parsed(db, user_id, record, parsed), parsed.stage_reasons

    async def skip(db, user_id):
        return None

    with monkeypatch.context() as patch:
        patch.setattr(own_money, "book", before_v2)
        patch.setattr(own_money, "backfill_once", skip)
        patch.setattr(requeue, "requeue_once", skip)
        await _pass(db, owner.id, corpus.UTKARSH_FASTAG)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense"  # the old reading: counted twice with the tolls

    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM(EMAILS))
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer" and row.counter_account_id == ids["tag"]
    assert row.user_edited is False
    month = await _month(db, owner.id)
    assert month.spent_minor == 0 and month.moved_minor == 452_200
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == owner.id,
                FinanceImportCursor.source == own_money.BACKFILL_SOURCE,
            )
        )
    ).scalar_one()
    assert marker.watermark == own_money.BACKFILL_VERSION == "own-money-v2"


def test_a_wallet_load_needs_load_wording_and_a_wallet_the_owner_tracks():
    card = _owned_account("card", "credit_card", "Utkarsh Small Finance Bank", "0618")
    tag = _owned_account("tag", "wallet", "ICICI Bank", "5569")
    tag.name = "ICICI FASTag TG08BG5569"
    paytm = _owned_account("paytm", "wallet", None, None)
    paytm.name = "Paytm Wallet"

    def flow(payee, owned=(card, tag, paytm), body=None):
        return own_money.classify(
            side="debit",
            account=card,
            account_kind="credit_card",
            payees=[payee],
            body=body or f"Rs.500 spent on card 0618 at {payee}",
            owner_name=OWNER,
            owned=list(owned),
        )

    for payee, counter in (
        ("FASTAG RECHARGE PAYTM", "tag"),
        ("ICICI FASTag Top-up", "tag"),
        ("PAYTM WALLET ADD MONEY", "paytm"),
        ("Add Money to Paytm Wallet", "paytm"),
    ):
        load = flow(payee)
        assert load is not None and load.rule == "wallet_load", payee
        assert load.booking_type == "transfer" and load.counter_account_id == counter, payee
    for payee in ("PAYTM MOBILE RECHARGE", "FASTAG RECHARGE FAILED - REFUND", "AMAZON PAY"):
        assert flow(payee) is None, payee
    assert flow("FASTAG RECHARGE PAYTM", owned=(card, paytm)) is None  # no tag tracked
    # No payee read: the alert's own words speak.
    load = flow(None, body="Rs.500 debited for FASTag recharge of vehicle TG08BG5569")
    assert load is not None and load.counter_account_id == "tag"


def test_the_tags_own_recharged_alert_is_read_onto_the_tag():
    assessment = verify.assess(
        EmailExtraction.model_validate(TAG_RECHARGED.llm),
        body=TAG_RECHARGED.body,
        dkim_domain=TAG_RECHARGED.dkim,
        received_at=TAG_RECHARGED.received,
        subject=TAG_RECHARGED.subject,
    )
    assert (assessment.direction, assessment.booking_type) == ("credit", "transfer")
    assert (assessment.account_kind, assessment.account_last4) == ("wallet", "5569")
    assert assessment.extras == {"toll_vehicle": "TG08BG5569"}
    # The model's claim is not enough: a recharge alert from a non-bank sender is no wallet credit.
    stranger = verify.assess(
        EmailExtraction.model_validate(TAG_RECHARGED.llm),
        body=TAG_RECHARGED.body,
        dkim_domain="example.com",
        received_at=TAG_RECHARGED.received,
        subject=TAG_RECHARGED.subject,
    )
    assert stranger.account_kind != "wallet" and stranger.action != verify.BOOK


# --- The owner's own name -----------------------------------------------------


async def test_a_stranger_with_the_owners_first_name_is_still_spending(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, STRANGER_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense" and row.status == "posted"
    assert (await _month(db, owner.id)).spent_minor == 5_000_000


async def test_an_unpaired_self_name_payment_asks_and_counts_nowhere(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, SELF_UNPAIRED_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.status == "needs_review" and row.direction == "transfer"
    assert row.review_question == "₹20,000 to AASISH R — moved to your own account?"
    assert row.review_options == [
        {"label": "Yes, my account", "patch": {"direction": "transfer"}},
        {"label": "No, a payment", "patch": {"direction": "expense"}},
    ]
    month = await _month(db, owner.id)
    assert month.spent_minor == 0 and month.moved_minor == 0
    assert month.needs_review_minor == 2_000_000


def test_owner_name_matching_is_tolerant_but_not_loose():
    match = own_money.is_own_name
    for payee in (
        "AASISH RAMPALLI",
        "Rampalli Aasish",
        "AASISH R",
        "Mr. Aasish  R",
        "aasish.r@okicici",
        "IMPS-AASISH-HDFC",
        "AASISHRAMPALLI",
        "NEFT-SELF",
    ):
        assert match(payee, OWNER), payee
    for payee in ("AASISH KUMAR", "Aasish K", "RAJESH KUMAR", "Swiggy", "", None):
        assert not match(payee, OWNER), payee
    assert not match("S", "S")  # a one-letter owner name matches nobody


def _owned_account(id, kind, institution, last4):
    from app.domains.finance.models import FinanceAccount

    return FinanceAccount(
        id=id, name=f"{institution} {kind}", kind=kind, institution=institution, last4=last4
    )


def test_a_merchant_that_merely_sounds_like_a_card_is_still_spending():
    bank = _owned_account("bank", "bank", "HDFC Bank", "9556")
    card = _owned_account("card", "credit_card", "HDFC Bank", "9649")
    owned = [bank, card]

    def flow(payee):
        return own_money.classify(
            side="debit",
            account=bank,
            account_kind="bank",
            payees=[payee],
            body=f"Rs.500 debited to {payee}",
            owner_name=OWNER,
            owned=owned,
        )

    for payee in ("CC AVENUE", "Credit Card Cafe", "CC Coffee House"):
        assert flow(payee) is None, payee
    for payee in ("HDFC Credit Card", "CC PAYMENT", "Credit Card Bill", "HDFC CC"):
        bill = flow(payee)
        assert bill is not None and bill.rule == "card_bill", payee


def test_a_shop_number_is_not_an_account_number():
    assert not own_money.names_last4("Shop No 4521", "4521")
    assert own_money.names_last4("A/c No. 4521", "4521")
    assert own_money.names_last4("account XX4521", "4521")
    assert own_money.names_last4("Card ending 4521", "4521")


# --- Investments and redemptions -----------------------------------------------


async def test_a_sip_mandate_through_the_clearing_corp_is_invested(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, SIP_MANDATE)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "investment" and row.status == "posted"  # low confidence answered
    assert row.counterparty == "ICCL"
    month = await _month(db, owner.id)
    assert month.spent_minor == 0 and month.invested_minor == 500_000
    assert [(p.platform, p.amount_minor) for p in month.invested_by_platform] == [("ICCL", 500_000)]


async def test_a_vested_deposit_in_usd_books_once_as_invested_in_vested(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, VESTED_DEBIT)
    report = await _pass(db, owner.id, corpus.VESTED_BUY)  # USD 500 (INR 43,210) confirmation
    assert report.by_status == {"merged": 1}
    (row,) = await _rows(db, owner.id)
    assert row.direction == "investment" and row.counterparty == "Vested"
    assert len(await _evidence(db, owner.id, row)) == 2
    month = await _month(db, owner.id)
    assert [(p.platform, p.amount_minor) for p in month.invested_by_platform] == [
        ("Vested", 4_321_000)
    ]


async def test_a_coindcx_buy_is_invested_under_coindcx(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, COINDCX_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.counterparty, row.status) == ("investment", "CoinDCX", "posted")


async def test_a_redemption_from_a_platform_comes_in_tagged_redemption(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, ZERODHA_PAYOUT)
    (row,) = await _rows(db, owner.id)
    assert (row.direction, row.counterparty, row.status) == ("income", "Zerodha", "posted")
    assert "redemption" in row.tags
    month = await _month(db, owner.id)
    assert month.income_minor == 2_500_000 and month.spent_minor == 0


def test_platform_allowlist_matches_whole_names_only():
    from app.domains.finance.capture.investments import platform_for

    assert platform_for(["ACH D- INDIAN CLEARING CORP-SIP4471209"]) == (True, "ICCL")
    assert platform_for(["NEBLIO TECHNOLOGIES PRIVATE LIMITED"]) == (True, "CoinDCX")
    assert platform_for(["ACH D- SIP HDFC MF"]) == (True, None)
    assert platform_for(["SIP N BITE CAFE"]) == (False, None)
    assert platform_for(["DHAN LAXMI STORES"]) == (False, None)
    assert platform_for(["Dhan"]) == (True, "Dhan")


# --- The owner stays in charge ------------------------------------------------


async def test_a_payee_rule_wins_over_the_self_name_rule(db, owner):
    await _accounts(db, owner.id)
    await finance_service.create_payee_rule(
        db, owner.id, {"match_key": "AASISH R", "direction": "expense"}
    )
    await db.commit()
    await _pass(db, owner.id, SELF_UNPAIRED_DEBIT)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense" and row.status == "posted"


async def test_a_row_the_owner_edited_is_never_paired_or_retyped(db, owner):
    await _accounts(db, owner.id)
    await _pass(db, owner.id, SELF_DEBIT)
    (debit,) = await _rows(db, owner.id)
    # The owner says it paid someone: an owner edit claims the row.
    await finance_service.update_transaction(
        db, owner.id, debit, {"direction": "expense", "status": "posted"}
    )
    await db.commit()
    assert debit.user_edited is True

    await _pass(db, owner.id, SELF_CREDIT)
    assert await own_money.reclassify_existing(db, owner.id) == 0
    rows = await _rows(db, owner.id)
    assert len(rows) == 2
    edited = next(row for row in rows if row.id == debit.id)
    assert edited.direction == "expense" and edited.counter_account_id is None


# --- Rows booked before #355 --------------------------------------------------


async def test_rows_booked_before_the_rules_are_fixed_once(db, owner, monkeypatch):
    await _accounts(db, owner.id)

    async def before_355(db, user_id, record, parsed, **_):
        return await pipeline.book_parsed(db, user_id, record, parsed), parsed.stage_reasons

    async def no_backfill(db, user_id):
        return None

    with monkeypatch.context() as patch:
        patch.setattr(own_money, "book", before_355)
        patch.setattr(own_money, "backfill_once", no_backfill)
        patch.setattr(requeue, "requeue_once", no_backfill)  # #354's re-read is later
        await _pass(
            db,
            owner.id,
            SELF_DEBIT,
            SELF_CREDIT,
            SIP_MANDATE,
            CARD_BILL_NEFT,
            ICICI_PAYMENT_RECEIVED,
            STRANGER_DEBIT,
        )
    month = await _month(db, owner.id)
    assert month.spent_minor > 0 and month.moved_minor == 0  # the old reading

    # The next pass (nothing new to read) runs the rules once over the ledger.
    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM(EMAILS))
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == owner.id,
                FinanceImportCursor.source == own_money.BACKFILL_SOURCE,
            )
        )
    ).scalar_one()
    assert marker.watermark == own_money.BACKFILL_VERSION

    rows = {row.external_ref: row for row in await _rows(db, owner.id)}
    assert set(rows) == {SELF_DEBIT.id, SIP_MANDATE.id, CARD_BILL_NEFT.id, STRANGER_DEBIT.id}
    assert rows[SELF_DEBIT.id].direction == "transfer"
    assert rows[SELF_DEBIT.id].status == "posted"
    assert rows[SELF_DEBIT.id].counter_account_id is not None
    assert rows[SIP_MANDATE.id].direction == "investment"
    assert rows[CARD_BILL_NEFT.id].direction == "transfer"
    assert rows[STRANGER_DEBIT.id].direction == "expense"
    month = await _month(db, owner.id)
    assert month.moved_minor == 5_000_000 + 1_500_000
    assert month.invested_minor == 500_000
    assert month.spent_minor == 5_000_000  # only the stranger
    assert all(row.user_edited is False for row in rows.values())

    # Idempotent: it never runs twice, and running the rules again changes nothing.
    assert await own_money.reclassify_existing(db, owner.id) == 0
    deleted = (
        await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == owner.id, FinanceTransaction.deleted_at.is_not(None)
            )
        )
    ).scalars()
    assert {row.external_ref for row in deleted} == {SELF_CREDIT.id, ICICI_PAYMENT_RECEIVED.id}
