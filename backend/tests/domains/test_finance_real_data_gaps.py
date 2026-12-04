"""Real-data gaps from the first live mailbox run (#354, v0.3.10).

Of the first 440 emails read, every ledger row waited and nothing posted. These
SYNTHETIC fixtures are modelled on the shapes behind the real counts:

- ICICI FASTag tolls (DKIM ``icici.bank.in``): "Toll transaction of Rs.45.00 … at
  DukkavanipalemTollPlaza for TG08BG5569", "₹105 at Chillakallu toll plaza", mall
  parking "Inorbit Mall Vizag toll plaza", and a return trip that pays PeddaAmberpet
  ₹100 twice in one day. They had no account (``no_account``) and Head "Fuel".
- Plain HDFC card / UPI spends the model was unsure how to categorise
  (``low_confidence``): "LIFE STYLE INTERNATION ₹8,551.80", UPI ₹20.
- HDFC UPI alerts whose account digits read "from account 9556" (unmasked).
- Rambling model questions ("… is this Anthropic e-mandate registration a charge
  you want booked now …?").

Vehicle numbers, references and digits are fakes. Each case stores the mail as the
Gmail sync does and runs the pass with the model stubbed by a recorded answer.
"""

from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.domains.finance import service as finance_service
from app.domains.finance.capture import fastag, own_money, pipeline, processor, requeue, verify
from app.domains.finance.capture.candidate import ParsedCandidate
from app.domains.finance.capture.extraction import PROMPT_VERSION, EmailExtraction
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceImportCursor
from app.domains.finance.models import FinanceAccount
from tests.domains import finance_email_corpus as corpus
from tests.domains.test_finance_email_pipeline import _record, _rows, _run, _store

ICICI = "icici.bank.in"
HDFC = "hdfcbank.bank.in"
RAMBLING = (
    "Is this toll at the plaza a charge you want booked now under Fuel, or something else to note?"
)


def _toll(id, subject, body, received, **llm) -> corpus.Email:
    return corpus.Email(
        id=id,
        sender="ICICI Bank FASTag <fastag@icici.bank.in>",
        subject=subject,
        dkim=ICICI,
        received=received,
        body=body,
        llm=corpus._alert(
            kind="bank_alert",
            institution="ICICI Bank",
            account_last4=None,
            head="Fuel",
            confidence=0.6,
            review_question=RAMBLING,
            **{"fastag": "toll", "vehicle": "TG08BG5569", **llm},
        ),
    )


DUKKA = _toll(
    "icici-fastag-dukka",
    "ICICI Bank FASTag: toll at DukkavanipalemTollPlaza",
    "Dear Customer, Toll transaction of Rs.45.00 has been processed at "
    "DukkavanipalemTollPlaza for TG08BG5569 on 10-11-2026 14:23:11. Transaction ID: "
    "845512345678. Available balance in your FASTag wallet is Rs.1,234.50. - ICICI Bank",
    datetime(2026, 11, 10, 9, 0),
    amount="Rs.45.00",
    merchant="DukkavanipalemTollPlaza",
    occurred_on="2026-11-10",
    occurred_at_text="10-11-2026 14:23:11",
    reference_id="845512345678",
    title="Toll at DukkavanipalemTollPlaza",
)
CHILLAKALLU = _toll(
    "icici-fastag-chillakallu",
    "ICICI Bank FASTag: toll at Chillakallu",
    "ICICI Bank FASTag: Rs.105.00 debited for toll at Chillakallu toll plaza for vehicle "
    "TG08BG5569 on 10-Nov-26 09:12. Avl Bal Rs.1,129.50",
    datetime(2026, 11, 10, 3, 50),
    amount="Rs.105.00",
    merchant="Chillakallu toll plaza",
    occurred_on="2026-11-10",
    occurred_at_text="10-Nov-26 09:12",
    title="Chillakallu toll",
)
INORBIT = _toll(
    "icici-fastag-inorbit",
    "ICICI Bank FASTag: parking at Inorbit Mall",
    "Dear Customer, Toll transaction of Rs.40.00 has been processed at Inorbit Mall Vizag "
    "toll plaza for TG08BG5569 on 11-11-2026 19:02:40. Transaction ID: 845512349999. "
    "Available balance in your FASTag wallet is Rs.1,089.50.",
    datetime(2026, 11, 11, 13, 40),
    amount="Rs.40.00",
    merchant="Inorbit Mall Vizag toll plaza",
    reference_id="845512349999",
    occurred_at_text="11-11-2026 19:02:40",
    occurred_on="2026-11-11",
)


def _pedda(n: int, txn: str, time: str, received: datetime) -> corpus.Email:
    return _toll(
        f"icici-fastag-pedda-{n}",
        f"ICICI Bank FASTag: toll at PeddaAmberpet ({n})",
        f"Dear Customer, Toll transaction of Rs.100.00 has been processed at "
        f"PeddaAmberpetTollPlaza for TG08BG5569 on 12-11-2026 {time}. Transaction ID: {txn}. "
        "Available balance in your FASTag wallet is Rs.989.50.",
        received,
        amount="Rs.100.00",
        merchant="PeddaAmberpetTollPlaza",
        reference_id=txn,
        occurred_at_text=f"12-11-2026 {time}",
        occurred_on="2026-11-12",
    )


PEDDA_OUT = _pedda(1, "845512340001", "08:05:10", datetime(2026, 11, 12, 2, 40))
PEDDA_BACK = _pedda(2, "845512340002", "19:42:55", datetime(2026, 11, 12, 14, 15))

LIFESTYLE = corpus.Email(
    id="hdfc-cc-lifestyle",
    sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
    subject="Alert : Update on your HDFC Bank Credit Card (Lifestyle)",
    dkim=HDFC,
    received=datetime(2026, 11, 12, 12, 40),
    body=(
        "Dear Card Member, Thank you for using your HDFC Bank Credit Card ending 2210 for "
        "Rs.8,551.80 at LIFE STYLE INTERNATION on 12-11-2026 18:02:11. Authorization code:- "
        "104512. After the above transaction, the available balance on your card is "
        "Rs.1,87,565.20 and the total outstanding is Rs.12,434.80."
    ),
    llm=corpus._alert(
        kind="card_alert",
        amount="Rs.8,551.80",
        account_last4="2210",
        institution="HDFC Bank",
        merchant="LIFE STYLE INTERNATION",
        occurred_on="2026-11-12",
        title="Lifestyle",
        head="Shopping",
        confidence=0.55,
        review_question="Is Rs. 8551.80 to LIFE STYLE INTERNATION yours, and which head?",
    ),
)

UPI_SMALL = corpus.Email(
    id="hdfc-upi-20",
    sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
    subject="You have done a UPI txn. Check details! (20)",
    dkim=HDFC,
    received=datetime(2026, 11, 12, 6, 0),
    body=(
        "Dear Customer, Rs.20.00 has been debited from account 9556 to VPA "
        "tea.stall@okaxis RAMU TEA on 12-11-26. Your UPI transaction reference number is "
        "631712345678."
    ),
    llm=corpus._alert(
        kind="upi_alert",
        amount="Rs.20.00",
        account_last4=None,  # the model missed the unmasked digits
        institution="HDFC Bank",
        counterparty="RAMU TEA",
        occurred_on="2026-11-12",
        reference_id="631712345678",
        title="UPI to Ramu Tea",
        head=None,
        confidence=0.5,
    ),
)


async def _own_hdfc(db, user_id, *last4s_kinds):
    for last4, kind in last4s_kinds:
        await finance_service.create_account(
            db,
            user_id,
            {
                "name": "HDFC Bank" if kind == "bank" else "HDFC Bank Credit Card",
                "kind": kind,
                "institution": "HDFC Bank",
                "last4": last4,
            },
        )
    await db.commit()


def _llm(*emails):
    return corpus.RecordedLLM(list(emails))


# The ICICI net-banking sample as a bank may send it with no account digits at all.
ICICI_NO_TAIL = corpus.Email(
    **{
        **corpus.ICICI_NETBANKING.__dict__,
        "body": "You have made an online payment of INR 412.71 towards Amazon Pay on Oct 25, "
        "2026 at 20:57 hours. In case you have not done this transaction, please call us.",
    }
)


# --- A. FASTag: the tag is the account ----------------------------------------


@pytest.mark.parametrize(
    ("plaza", "pretty"),
    [
        ("DukkavanipalemTollPlaza", "Dukkavanipalem toll plaza"),
        ("Chillakallu toll plaza", "Chillakallu toll plaza"),
        ("PEDDA AMBERPET TOLL PLAZA", "Pedda Amberpet toll plaza"),
        ("PeddaAmberpet", "Pedda Amberpet toll plaza"),
        ("Inorbit Mall Vizag toll plaza", "Inorbit Mall Vizag toll plaza"),
    ],
)
def test_plaza_names_read_like_a_person_wrote_them(plaza, pretty):
    assert fastag.pretty_plaza(plaza) == pretty


def test_the_models_toll_claims_are_verified_against_the_body():
    assert fastag.verified_vehicle("tg 08 bg-5569", DUKKA.body) == "TG08BG5569"
    spaced = "Toll txn of Rs 60 at Pullur toll plaza for TG 08 BG 5569 on 1-11-26"
    assert fastag.verified_vehicle("TG08BG5569", spaced) == "TG08BG5569"
    assert fastag.verified_vehicle("TG08BG5569", "Rs.45.00 debited, no plate here") is None
    assert fastag.verified_vehicle("MH 400013", "PIN MH 400013") is None  # not a plate
    assert fastag.plaza_in(DUKKA.body, [None, "DukkavanipalemTollPlaza"]) == (
        "DukkavanipalemTollPlaza"
    )
    assert fastag.plaza_in(DUKKA.body, ["Somewhere Else"]) is None
    assert fastag.time_in(DUKKA.body, "10-11-2026 14:23:11") == "14:23:11"
    assert fastag.time_in(DUKKA.body, "10-11-2026 09:00") is None  # not in the body
    toll = fastag.Toll("TG08BG5569", "5569", None, "845512345678", "14:23:11")
    assert toll.key(date(2026, 11, 10)) == "toll:845512345678"
    chill = fastag.Toll("TG08BG5569", "5569", None, None, "09:12")
    assert chill.key(date(2026, 11, 10)) == "toll:TG08BG5569:2026-11-10T09:12"
    assert fastag.Toll(None, None, None, None, None).key(date(2026, 11, 10)) is None
    assert fastag.wallet_name("ICICI Bank") == "ICICI FASTag"


def test_verification_gives_a_toll_its_wallet_and_proves_it_a_charge():
    extraction = EmailExtraction.model_validate(DUKKA.llm)
    assessment = verify.assess(
        extraction, body=DUKKA.body, dkim_domain=ICICI, received_at=DUKKA.received
    )
    assert assessment.action == verify.BOOK and assessment.reasons == ()
    assert (assessment.account_last4, assessment.account_kind) == ("5569", "wallet")
    assert (assessment.direction, assessment.booking_type) == ("debit", "expense")
    assert assessment.extras["toll_key"] == "toll:845512345678"


async def test_tolls_book_on_one_icici_fastag_with_travel_toll_and_the_plaza(db, sample_user):
    user_id = sample_user.id
    await _run(db, user_id, DUKKA, CHILLAKALLU, INORBIT, llm=_llm(DUKKA, CHILLAKALLU, INORBIT))
    (wallet,) = await finance_service.list_accounts(db, user_id)
    wallet_id = wallet.id
    assert (wallet.name, wallet.kind, wallet.last4, wallet.institution) == (
        "ICICI FASTag TG08BG5569",
        "wallet",
        "5569",
        "ICICI Bank",
    )
    assert not wallet.discovered  # the tag the issuer charged: nobody is asked
    rows = await _rows(db, user_id)
    assert len(rows) == 3
    travel = (await finance_service.resolve_head(db, user_id, name="Travel", create=False)).id
    by_title = {row.title: row for row in rows}
    assert set(by_title) == {
        "Toll at Dukkavanipalem toll plaza",
        "Toll at Chillakallu toll plaza",
        "Toll at Inorbit Mall Vizag toll plaza",
    }
    for row in rows:
        assert row.account_id == wallet.id and row.direction == "expense"
        assert row.head_id == travel  # never the model's "Fuel"
        assert row.tags[:2] == ["car", "toll"]
        # A toll is a proven spend on the owner's tag: it posts, no question.
        assert row.status == "posted"
    assert by_title["Toll at Chillakallu toll plaza"].place == "Vijayawada"  # the plaza table
    assert by_title["Toll at Dukkavanipalem toll plaza"].place == "Dukkavanipalem"

    # The wallet's balance is never money on hand.
    wallet = await finance_service.get_account(db, user_id, wallet_id)
    await finance_service.update_account(db, user_id, wallet, {"balance_minor": 50_000})
    overview = await finance_service.get_overview(db, user_id, as_of=date(2026, 11, 16))
    assert overview.components.money_on_hand_minor == 0


# --- B. A return trip is two tolls --------------------------------------------


async def test_a_return_trip_through_one_plaza_is_two_tolls(db, sample_user):
    user_id = sample_user.id
    await _run(db, user_id, PEDDA_OUT, PEDDA_BACK, llm=_llm(PEDDA_OUT, PEDDA_BACK))
    rows = await _rows(db, user_id)
    assert len(rows) == 2 and {row.amount_minor for row in rows} == {10_000}
    candidates = (await db.execute(select(FinanceCaptureCandidate))).scalars().all()
    assert all("possible_duplicate" not in (c.review_reasons or []) for c in candidates)
    assert {c.reference_id for c in candidates} == {"toll:845512340001", "toll:845512340002"}


async def test_tolls_without_a_reference_are_told_apart_by_their_time(db, sample_user):
    morning = _toll(
        "icici-fastag-chill-am",
        "ICICI Bank FASTag: toll at Chillakallu (am)",
        CHILLAKALLU.body,
        datetime(2026, 11, 10, 3, 50),
        amount="Rs.105.00",
        merchant="Chillakallu toll plaza",
        occurred_on="2026-11-10",
        occurred_at_text="10-Nov-26 09:12",
    )
    evening = _toll(
        "icici-fastag-chill-pm",
        "ICICI Bank FASTag: toll at Chillakallu (pm)",
        CHILLAKALLU.body.replace("09:12", "18:47"),
        datetime(2026, 11, 10, 13, 20),
        amount="Rs.105.00",
        merchant="Chillakallu toll plaza",
        occurred_on="2026-11-10",
        occurred_at_text="10-Nov-26 18:47",
    )
    repeat = _toll(
        "icici-fastag-chill-pm-again",
        "ICICI Bank FASTag: toll at Chillakallu (pm, again)",
        evening.body,
        datetime(2026, 11, 10, 13, 21),
        amount="Rs.105.00",
        merchant="Chillakallu toll plaza",
        occurred_on="2026-11-10",
        occurred_at_text="10-Nov-26 18:47",
    )
    report = await _run(
        db, sample_user.id, morning, evening, repeat, llm=_llm(morning, evening, repeat)
    )
    assert report.by_status == {"posted": 2, "merged": 1}  # the repeat alert is the same toll
    assert len(await _rows(db, sample_user.id)) == 2


# --- C. A proven spend posts whatever the model's doubt ------------------------


async def test_a_proven_card_spend_posts_with_the_models_head(db, sample_user):
    user_id = sample_user.id
    await _own_hdfc(db, user_id, ("2210", "credit_card"))
    await _run(db, user_id, LIFESTYLE, llm=_llm(LIFESTYLE), own=False)
    (row,) = await _rows(db, user_id)
    assert row.status == "posted" and row.direction == "expense"
    head = await finance_service.get_head(db, user_id, row.head_id)
    assert head.name == "Shopping"


async def test_a_proven_card_spend_with_no_head_posts_without_one(db, sample_user):
    user_id = sample_user.id
    await _own_hdfc(db, user_id, ("2210", "credit_card"))
    headless = corpus.Email(**{**LIFESTYLE.__dict__, "llm": {**LIFESTYLE.llm, "head": None}})
    await _run(db, user_id, headless, llm=_llm(headless), own=False)
    (row,) = await _rows(db, user_id)
    assert row.status == "posted" and row.head_id is None


async def test_a_doubtful_upi_debit_is_spending_on_the_account_code_read(db, sample_user):
    # A debit verb proves the direction; a plain debit is spending unless the owner says so.
    user_id = sample_user.id
    await _own_hdfc(db, user_id, ("9556", "bank"))
    await _run(db, user_id, UPI_SMALL, llm=_llm(UPI_SMALL), own=False)
    (row,) = await _rows(db, user_id)
    assert row.status == "posted" and row.direction == "expense"
    # E: "from account 9556" is the owner's account even though the model missed it.
    (account,) = await finance_service.list_accounts(db, user_id)
    assert row.account_id == account.id


# --- D. Short deterministic questions ------------------------------------------


def test_every_question_is_short_and_code_formatted():
    day = date(2026, 11, 12)

    def ask(reason, direction="expense", payee="NEERAM CONSTRUCTIONS", accounts=None):
        return pipeline.review_prompt(
            reason,
            amount_minor=251_200,
            payee=payee,
            direction=direction,
            day=day,
            accounts=accounts,
        )

    assert ask("type_unclear")[0] == "₹2,512 to NEERAM CONSTRUCTIONS — spending or money moved?"
    assert [o["label"] for o in ask("type_conflict")[1]] == [
        "Spending",
        "Moved to my account",
        "Investment",
    ]
    assert ask("low_confidence", "income", "ACME")[0] == "₹2,512 from ACME — income or money moved?"
    assert ask("possible_duplicate") == (
        "₹2,512 to NEERAM CONSTRUCTIONS again on 12 Nov — a separate payment?",
        [
            {"label": "Yes, separate", "patch": {}},
            {"label": "No, same one", "patch": {"duplicate_answer": "same"}},
        ],
    )
    assert ask("amount_unanchored")[0] == "Check the amount: ₹2,512 to NEERAM CONSTRUCTIONS?"
    assert ask("amount_ambiguous")[0] == "Check the amount: ₹2,512 to NEERAM CONSTRUCTIONS?"
    account = FinanceAccount(id="a1", name="HDFC Bank", kind="bank", last4="9556")
    assert ask("no_account", accounts=[account]) == (
        "Which account paid ₹2,512 to NEERAM CONSTRUCTIONS?",
        [{"label": "HDFC Bank ••9556", "patch": {"account_id": "a1"}}],
    )
    # No account to offer: the owner says whether it is theirs.
    assert ask("no_account")[0] == "Is ₹2,512 to NEERAM CONSTRUCTIONS yours?"


async def test_which_account_paid_offers_the_owners_accounts_and_answering_posts(db, sample_user):
    user_id = sample_user.id
    # Two HDFC bank accounts: the sender's bank alone cannot say which one paid.
    await _own_hdfc(db, user_id, ("9556", "bank"), ("7788", "bank"), ("2210", "credit_card"))
    unknown = corpus.Email(
        **{
            **UPI_SMALL.__dict__,
            "id": "hdfc-upi-no-digits",
            "subject": "You have done a UPI txn. Check details! (no digits)",
            "body": "Dear Customer, Rs.20.00 has been debited to VPA tea.stall@okaxis RAMU TEA "
            "on 12-11-26. Your UPI transaction reference number is 631712345679.",
            "llm": {**UPI_SMALL.llm, "reference_id": "631712345679", "confidence": 0.9},
        }
    )
    await _run(db, user_id, unknown, llm=_llm(unknown), own=False)
    (row,) = await _rows(db, user_id)
    assert row.status == "needs_review" and row.account_id is None
    assert row.review_question == "Which account paid ₹20 to RAMU TEA?"
    banks = [a for a in await finance_service.list_accounts(db, user_id) if a.kind == "bank"]
    assert sorted(o["label"] for o in row.review_options) == [
        "HDFC Bank ••7788",
        "HDFC Bank ••9556",
    ]
    assert {o["patch"]["account_id"] for o in row.review_options} == {a.id for a in banks}
    chosen = row.review_options[0]["patch"]["account_id"]
    await finance_service.update_transaction(
        db, user_id, row, {**row.review_options[0]["patch"], "status": "posted"}
    )
    assert row.status == "posted" and row.account_id == chosen


# --- D2. The sender's bank is the account when the body shows no digits --------


async def _own(db, user_id, institution, *accounts):
    for last4, kind in accounts:
        await finance_service.create_account(
            db,
            user_id,
            {
                "name": institution if kind == "bank" else f"{institution} Credit Card",
                "kind": kind,
                "institution": institution,
                "last4": last4,
            },
        )
    await db.commit()


async def test_an_alert_with_no_digits_resolves_to_the_senders_only_account(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "HDFC Bank", ("9556", "bank"))
    await _own(db, user_id, "ICICI Bank", ("9947", "bank"), ("9001", "credit_card"))
    await _run(db, user_id, ICICI_NO_TAIL, llm=_llm(ICICI_NO_TAIL), own=False)
    (row,) = await _rows(db, user_id)
    icici = next(
        a
        for a in await finance_service.list_accounts(db, user_id)
        if a.institution == "ICICI Bank" and a.kind == "bank"
    )
    assert row.account_id == icici.id
    assert row.review_question is None or "Which account" not in row.review_question
    candidate = (await db.execute(select(FinanceCaptureCandidate))).scalars().one()
    assert verify.NO_ACCOUNT not in (candidate.review_reasons or [])
    assert candidate.account_id == icici.id


async def test_two_accounts_at_the_senders_bank_still_ask_and_offer_only_that_bank(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "HDFC Bank", ("9556", "bank"))
    await _own(db, user_id, "ICICI Bank", ("9947", "bank"), ("1122", "bank"))
    await _run(db, user_id, ICICI_NO_TAIL, llm=_llm(ICICI_NO_TAIL), own=False)
    (row,) = await _rows(db, user_id)
    assert row.status == "needs_review" and row.account_id is None
    assert row.review_question == "Which account paid ₹412.71 to Amazon Pay?"
    assert sorted(o["label"] for o in row.review_options) == [
        "ICICI Bank ••1122",
        "ICICI Bank ••9947",
    ]


async def test_a_sender_with_no_account_of_its_own_still_offers_every_account(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "HDFC Bank", ("9556", "bank"))
    await _run(db, user_id, ICICI_NO_TAIL, llm=_llm(ICICI_NO_TAIL), own=False)
    (row,) = await _rows(db, user_id)
    assert row.account_id is None
    assert [o["label"] for o in row.review_options] == ["HDFC Bank ••9556"]


async def test_the_requeue_resolves_a_waiting_row_the_same_way(db, sample_user):
    user_id = sample_user.id
    await _run(db, user_id, ICICI_NO_TAIL, llm=_llm(ICICI_NO_TAIL), own=False)
    (row,) = await _rows(db, user_id)
    assert row.status == "needs_review" and row.account_id is None
    await _own(db, user_id, "ICICI Bank", ("9947", "bank"))
    await requeue.requeue_existing(db, user_id)
    await db.commit()
    await db.refresh(row)
    icici = (await finance_service.list_accounts(db, user_id))[0]
    assert row.account_id == icici.id
    assert row.review_question is None or "Which account" not in row.review_question


async def test_a_masked_tail_resolves_the_one_icici_account_that_ends_with_it(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "HDFC Bank", ("9556", "bank"))
    await _own(db, user_id, "ICICI Bank", ("0123", "bank"), ("4567", "bank"))
    email = corpus.ICICI_NETBANKING
    await _run(db, user_id, email, llm=_llm(email), own=False)
    (row,) = await _rows(db, user_id)
    account = await finance_service.get_account(db, user_id, row.account_id)
    assert (account.institution, account.last4) == ("ICICI Bank", "0123")
    assert row.review_question is None or "Which account" not in row.review_question
    candidate = (await db.execute(select(FinanceCaptureCandidate))).scalars().one()
    assert verify.NO_ACCOUNT not in (candidate.review_reasons or [])


async def test_a_tail_no_account_at_the_bank_ends_with_keeps_the_question(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "ICICI Bank", ("4567", "bank"))  # the sole account, but not XX123
    row = await _asked_without_account(db, user_id, corpus.ICICI_NETBANKING)
    assert row.review_question == "Which account paid ₹412.71 to Amazon Pay?"
    assert [o["label"] for o in row.review_options] == ["ICICI Bank ••4567"]


async def test_two_accounts_ending_with_the_tail_ask_and_list_those_first(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "ICICI Bank", ("4567", "bank"), ("5123", "bank"), ("9123", "bank"))
    row = await _asked_without_account(db, user_id, corpus.ICICI_NETBANKING)
    first_two = sorted(o["label"] for o in row.review_options[:2])
    assert first_two == ["ICICI Bank ••5123", "ICICI Bank ••9123"]


def _variant(email, **changes):
    llm = {**email.llm, **changes.pop("llm", {})}
    return corpus.Email(**{**email.__dict__, **changes, "llm": llm})


_HDFC_DEBIT_CARD = corpus.Email(
    id="hdfc-debit-card-no-digits",
    sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
    subject="Alert : Update on your HDFC Bank Debit Card",
    dkim=HDFC,
    received=datetime(2026, 11, 12, 9, 0),
    body="Dear Customer, Rs.640.00 spent on your HDFC Bank Debit Card at STORE on 12-11-2026.",
    llm=corpus._alert(
        kind="card_alert",
        amount="Rs.640.00",
        account_last4=None,
        institution="HDFC Bank",
        merchant="STORE",
        occurred_on="2026-11-12",
        title="Store",
    ),
)
_HDFC_CARD_BILL = corpus.Email(
    id="hdfc-card-bill-no-digits",
    sender="HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>",
    subject="Payment received towards your HDFC Bank Credit Card",
    dkim=HDFC,
    received=datetime(2026, 11, 12, 9, 5),
    body=(
        "Dear Customer, Rs.5,000.00 was received towards your HDFC Bank Credit Card on 12-11-2026."
    ),
    llm=corpus._alert(
        kind="bank_alert",
        direction="credit",
        transaction_type="transfer",
        amount="Rs.5,000.00",
        account_last4=None,
        institution="HDFC Bank",
        occurred_on="2026-11-12",
        title="Card bill",
    ),
)


async def _asked_without_account(db, user_id, email):
    await _run(db, user_id, email, llm=_llm(email), own=False)
    (row,) = await _rows(db, user_id)
    assert row.account_id is None
    return row


async def test_a_debit_card_alert_never_lands_on_the_senders_credit_card(db, sample_user):
    user_id = sample_user.id
    await _own_hdfc(db, user_id, ("2210", "credit_card"))
    await _asked_without_account(db, user_id, _HDFC_DEBIT_CARD)


async def test_a_card_bill_payment_never_lands_on_the_senders_bank_account(db, sample_user):
    user_id = sample_user.id
    await _own_hdfc(db, user_id, ("9556", "bank"))
    await _asked_without_account(db, user_id, _HDFC_CARD_BILL)


async def test_an_account_with_no_institution_is_never_auto_picked(db, sample_user):
    user_id = sample_user.id
    await finance_service.create_account(
        db, user_id, {"name": "Salary", "kind": "bank", "last4": "5555"}
    )
    await db.commit()
    await _asked_without_account(db, user_id, ICICI_NO_TAIL)


async def test_an_account_with_no_institution_is_not_offered_beside_the_banks_own(db, sample_user):
    user_id = sample_user.id
    await finance_service.create_account(
        db, user_id, {"name": "Salary", "kind": "bank", "last4": "5555"}
    )
    await _own(db, user_id, "ICICI Bank", ("9947", "bank"), ("1122", "bank"))
    row = await _asked_without_account(db, user_id, ICICI_NO_TAIL)
    assert sorted(o["label"] for o in row.review_options) == [
        "ICICI Bank ••1122",
        "ICICI Bank ••9947",
    ]


async def test_a_card_issuer_sender_never_lands_on_a_same_named_savings_account(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "SBI", ("4321", "bank"))
    sbi_card = _variant(
        ICICI_NO_TAIL,
        id="sbicard-no-digits",
        sender="SBI Card <onlinesbicard@sbicard.com>",
        subject="Transaction alert from SBI Card",
        dkim="sbicard.com",
        llm={"institution": "SBI Card"},
    )
    await _asked_without_account(db, user_id, sbi_card)


async def test_a_discovered_account_at_the_same_bank_keeps_the_question(db, sample_user):
    user_id = sample_user.id
    await _own(db, user_id, "ICICI Bank", ("9947", "bank"))
    await finance_service.create_account(
        db,
        user_id,
        {
            "name": "ICICI Bank",
            "kind": "bank",
            "institution": "ICICI Bank",
            "last4": "1122",
            "discovered": True,
        },
    )
    await db.commit()
    await _asked_without_account(db, user_id, ICICI_NO_TAIL)


# --- E. Account digits in the forms banks write them ---------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Rs.2000.00 has been debited from account 9556 to VPA abc@ybl",
        "Rs.2000.00 has been debited from your A/c 9556 to VPA abc@ybl",
        "Rs.2000.00 has been debited from your a/c no. 9556 to VPA abc@ybl",
        "Rs.2000.00 has been debited from your account ending 9556 to VPA abc@ybl",
        "Rs.2000.00 has been debited from your A/c **9556 to VPA abc@ybl",
        "Account Number: XXXXXXXX9556. Amount Debited: INR 2,000.00",
    ],
)
def test_account_digits_are_read_in_every_form_banks_write(body):
    assert verify.last4_in_body("9556", body) == "9556"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Rs.2000.00 has been debited from account 9556 to VPA abc@ybl", "9556"),
        ("Rs.80000.00 is credited to your A/c **9556 by VPA x@okicici", "9556"),
        # Unmasked digits only as exactly four, right after an account word.
        ("Rs.2000.00 has been debited from account 509556 to VPA abc@ybl", None),
        ("Rs.2000.00 debited from 9556 to VPA abc@ybl", None),
        # The payee's account is not the owner's; two accounts named: unknown.
        ("Rs.500 sent to A/c XX4321 of RAVI", None),
        ("Rs.500 debited from account 9556 to your a/c XX1002", None),
    ],
)
def test_code_reads_the_owners_own_account_when_the_model_missed_it(body, expected):
    assert verify.own_last4(body) == expected


# --- F. Rows already booked are re-applied once, in place ----------------------


async def _legacy(db, user_id, email, *, reasons, merchant=..., question=RAMBLING, kind="expense"):
    """A row as v0.3.9 booked it: no account, the model's Head and question."""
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
        kind=kind,
        amount_minor=verify.parse_amount_minor(email.llm["amount"]),
        merchant=email.llm.get("merchant") if merchant is ... else merchant,
        occurred_on=date.fromisoformat(email.llm["occurred_on"]),
        account_last4=None,
        account_kind=None,
        reference_id=None,
        trusted=True,
        title=email.llm.get("title"),
        counterparty=(email.llm.get("counterparty") or email.llm.get("merchant"))
        if merchant is ...
        else merchant,
        head_id=context.heads.get("fuel"),
        stage_reason=reasons[0],
        stage_reasons=tuple(reasons),
        review_question=question,
    )
    outcome = await pipeline.book_parsed(db, user_id, record, parsed)
    await db.commit()
    return outcome.transaction_id


async def test_the_requeue_rebooks_v039_rows_in_place_once(db, sample_user):
    user_id = sample_user.id
    db.add(
        FinanceImportCursor(
            user_id=user_id, source="flow-backfill", watermark=own_money.BACKFILL_VERSION
        )
    )
    await db.commit()
    dukka = await _legacy(db, user_id, DUKKA, reasons=["no_account"])
    out = await _legacy(db, user_id, PEDDA_OUT, reasons=["no_account"])
    back = await _legacy(db, user_id, PEDDA_BACK, reasons=["no_account"], merchant=None)
    edited = await _legacy(db, user_id, CHILLAKALLU, reasons=["no_account"])
    row = await finance_service.get_transaction(db, user_id, edited)
    await finance_service.update_transaction(db, user_id, row, {"title": "My toll"})
    await db.commit()
    backs = await finance_service.get_transaction(db, user_id, back)
    assert (await finance_service.get_transaction(db, user_id, dukka)).review_question == RAMBLING
    found = (
        (
            await db.execute(
                select(FinanceCaptureCandidate).where(
                    FinanceCaptureCandidate.transaction_id == back
                )
            )
        )
        .scalars()
        .all()
    )
    (candidate,) = found
    assert candidate.review_reasons == ["possible_duplicate", "no_account"]  # the v0.3.9 state
    assert backs.status == "needs_review"

    await requeue.requeue_once(db, user_id)
    db.expire_all()
    rows = {row.id: row for row in await _rows(db, user_id)}
    assert set(rows) == {dukka, out, back, edited}  # in place: no new row, none removed
    (wallet,) = await finance_service.list_accounts(db, user_id)
    assert wallet.kind == "wallet" and wallet.last4 == "5569"
    travel = (await finance_service.resolve_head(db, user_id, name="Travel", create=False)).id
    for row_id in (dukka, out, back):
        row = rows[row_id]
        assert row.account_id == wallet.id and row.head_id == travel
        assert row.tags[:2] == ["car", "toll"]
        # The tag the issuer charged is the owner's: every re-booked toll posts.
        assert row.status == "posted"
    assert not wallet.discovered
    assert rows[out].title == "Toll at Pedda Amberpet toll plaza"
    await db.refresh(candidate)
    assert not candidate.review_reasons  # the return trip is not a repeat
    # The owner's edit stands: the requeue never touches an edited row.
    assert rows[edited].title == "My toll" and rows[edited].account_id is None

    # Once only.
    marker = (
        await db.execute(
            select(FinanceImportCursor).where(FinanceImportCursor.source == "capture-requeue")
        )
    ).scalar_one()
    assert marker.watermark == requeue.REQUEUE_VERSION
    assert await requeue.requeue_existing(db, user_id) == 0  # idempotent if re-run
    assert await requeue.requeue_v2(db, user_id) == 0


async def test_the_requeue_posts_a_proven_spend_that_waited_on_confidence(db, sample_user):
    user_id = sample_user.id
    db.add(
        FinanceImportCursor(
            user_id=user_id, source="flow-backfill", watermark=own_money.BACKFILL_VERSION
        )
    )
    await _own_hdfc(db, user_id, ("2210", "credit_card"))
    row_id = await _legacy(db, user_id, LIFESTYLE, reasons=["low_confidence"])
    candidate = (await db.execute(select(FinanceCaptureCandidate))).scalar_one()
    assert candidate.account_id is None
    await requeue.requeue_once(db, user_id)
    row = await finance_service.get_transaction(db, user_id, row_id)
    (card,) = await finance_service.list_accounts(db, user_id)
    assert row.status == "posted" and row.account_id == card.id


async def test_the_requeue_rewrites_other_rows_questions_in_codes_words(db, sample_user):
    user_id = sample_user.id
    db.add(
        FinanceImportCursor(
            user_id=user_id, source="flow-backfill", watermark=own_money.BACKFILL_VERSION
        )
    )
    unclear = corpus.Email(
        **{
            **UPI_SMALL.__dict__,
            "id": "hdfc-upi-unclear",
            "subject": "You have done a UPI txn. Check details! (unclear)",
            "body": "Dear Customer, Rs.2,000.00 to VPA shop@ybl ABC SHOP on 12-11-26.",
            "llm": {**UPI_SMALL.llm, "amount": "Rs.2,000.00", "direction": None},
        }
    )
    unclear_id = await _legacy(
        db,
        user_id,
        unclear,
        reasons=["type_unclear", "no_account"],
        question="₹2,000 to ABC SHOP — is this a payment you made or a refund to note?",
    )
    anchored = corpus.Email(
        **{
            **unclear.__dict__,
            "id": "hdfc-upi-unanchored",
            "subject": "You have done a UPI txn. Check details! (unanchored)",
            "body": "Dear Customer, Rs.3,000.00 to VPA shop@ybl ABC SHOP on 12-11-26.",
            "llm": {**unclear.llm, "amount": "Rs.3,000.00"},
        }
    )
    # A reason the requeue does not re-verify: same state, code's question.
    other_id = await _legacy(
        db,
        user_id,
        anchored,
        reasons=["amount_unanchored", "no_account"],
        question="Is Rs. 2000.00 to ABC SHOP yours, and which head should it go under?",
    )
    await requeue.requeue_once(db, user_id)
    unclear_row = await finance_service.get_transaction(db, user_id, unclear_id)
    assert unclear_row.status == "needs_review"
    assert unclear_row.review_question == "₹2,000 to RAMU TEA — spending or money moved?"
    other = await finance_service.get_transaction(db, user_id, other_id)
    assert other.status == "needs_review"
    assert other.review_question == "Check the amount: ₹3,000 to RAMU TEA?"


async def test_the_requeue_finds_the_hdfc_account_the_model_missed(db, sample_user):
    user_id = sample_user.id
    db.add(
        FinanceImportCursor(
            user_id=user_id, source="flow-backfill", watermark=own_money.BACKFILL_VERSION
        )
    )
    await _own_hdfc(db, user_id, ("9556", "bank"))
    legacy = corpus.Email(
        **{**UPI_SMALL.__dict__, "llm": {**UPI_SMALL.llm, "direction": None, "confidence": 0.9}}
    )
    row_id = await _legacy(db, user_id, legacy, reasons=["type_unclear", "no_account"])
    await requeue.requeue_once(db, user_id)
    row = await finance_service.get_transaction(db, user_id, row_id)
    (account,) = await finance_service.list_accounts(db, user_id)
    # "debited from account 9556": the verb proves the debit, code reads the digits.
    assert row.status == "posted" and row.account_id == account.id


async def test_a_repeat_answer_is_rejected_on_a_row_not_asking_it(db, sample_user):
    user_id = sample_user.id
    await _own_hdfc(db, user_id, ("2210", "credit_card"))
    await _run(db, user_id, LIFESTYLE, llm=_llm(LIFESTYLE), own=False)
    (row,) = await _rows(db, user_id)
    with pytest.raises(ValueError, match="repeat"):
        await finance_service.update_transaction(db, user_id, row, {"duplicate_answer": "same"})
    assert row.deleted_at is None
