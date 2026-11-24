"""Amazon Pay mail and the bank / card alerts that report the same payment (#544).

The payment mail is the one real sample (23 Nov 2026, a ₹488.31 IRCTC ticket paid
from the Amazon Pay balance), as Gmail hands it over: plain text and the simple HTML
part (``html_to_text`` reads the HTML the way the sync does when the plain part is a
stub). The name is fake. The refund / cashback mails are synthetic: no real sample
exists, so their wording is a plausible guess.

Each email carries the model's recorded answer; :class:`FakeLLM` replays it by subject,
so the pass never calls a model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

AMAZON_PAY_SENDER = "Amazon Pay India <no-reply@amazonpay.in>"
AMAZON_PAY_DKIM = "amazonpay.in"
HDFC_SENDER = "HDFC Bank InstaAlerts <alerts@hdfcbank.bank.in>"
HDFC_DKIM = "hdfcbank.bank.in"
CARD_LAST4 = "2210"


@dataclass(frozen=True)
class Mail:
    id: str
    sender: str
    subject: str
    dkim: str | None
    received: datetime
    body: str
    llm: dict = field(default_factory=dict)


IRCTC_SUBJECT = "Your payment of ₹ 488.31 to IRCTC APP. was successful"

IRCTC_PAYMENT_TEXT = (
    "Hi Ravi, Your payment to IRCTC APP. was Approved. Paid to IRCTC APP. Amount ₹488.31. "
    "Seller IRCTC APP. IRCTC APP. Id 100006999557754. Transaction ID P04-8723952-0919960. "
    "Payment date Monday, 23 November, 2026 11:01:00 AM IST. View all transactions. "
    "Contact Information: To report any unauthorized transaction, please click here"
)

IRCTC_PAYMENT_HTML = """<html><body>
<table><tr><td><p>Hi Ravi,</p>
<p>Your payment to IRCTC APP. was Approved.</p>
<table>
<tr><td>Paid to</td><td>IRCTC APP.</td></tr>
<tr><td>Amount</td><td>&#8377;488.31</td></tr>
<tr><td>Seller</td><td>IRCTC APP.</td></tr>
<tr><td>IRCTC APP. Id</td><td>100006999557754</td></tr>
<tr><td>Transaction ID</td><td>P04-8723952-0919960</td></tr>
<tr><td>Payment date</td><td>Monday, 23 November, 2026 11:01:00 AM IST</td></tr>
</table>
<p><a href="https://www.amazon.in/pay/history">View all transactions</a></p>
<p>Contact Information: To report any unauthorized transaction, please
<a href="https://www.amazon.in/gp/help">click here</a></p>
</td></tr></table>
</body></html>"""

IRCTC_ANSWER = {
    "kind": "bank_alert",
    "amount": "₹488.31",
    "currency": "INR",
    "direction": "debit",
    "institution": "Amazon Pay",
    "merchant": "IRCTC APP.",
    "counterparty": "IRCTC APP.",
    "occurred_at_text": "Monday, 23 November, 2026 11:01:00 AM IST",
    "occurred_on": "2026-11-23",
    "reference_id": "P04-8723952-0919960",
    "title": "IRCTC train ticket",
    "head": "Travel",
    "tags": [],
    "transaction_type": "expense",
    "confidence": 0.9,
}

# 11:01 IST on 23 Nov is 05:31 UTC.
IRCTC_RECEIVED = datetime(2026, 11, 23, 5, 31)


def irctc_payment(*, html: bool = False, mail_id: str = "amazonpay-irctc-23nov") -> Mail:
    """The real Amazon Pay payment mail, as its plain or its HTML part."""
    if html:
        from app.domains.finance.capture.gmail_client import html_to_text

        body = html_to_text(IRCTC_PAYMENT_HTML)
    else:
        body = IRCTC_PAYMENT_TEXT
    return Mail(
        id=mail_id,
        sender=AMAZON_PAY_SENDER,
        subject=IRCTC_SUBJECT,
        dkim=AMAZON_PAY_DKIM,
        received=IRCTC_RECEIVED,
        body=body,
        llm=dict(IRCTC_ANSWER),
    )


def card_charge(
    *,
    merchant: str,
    subject: str,
    mail_id: str,
    amount: str = "488.31",
    day: str = "23-11-2026",
    received: datetime = datetime(2026, 11, 23, 5, 32),
) -> Mail:
    """An HDFC credit card's own charge alert on card ending 2210."""
    body = (
        f"Dear Card Member, Thank you for using your HDFC Bank Credit Card ending {CARD_LAST4} "
        f"for Rs.{amount} at {merchant} on {day} 11:01:20. Authorization code:- 004512. "
        "If you have not done this transaction, please call on 18002586161."
    )
    return Mail(
        id=mail_id,
        sender=HDFC_SENDER,
        subject=subject,
        dkim=HDFC_DKIM,
        received=received,
        body=body,
        llm={
            "kind": "card_alert",
            "amount": f"Rs.{amount}",
            "currency": "INR",
            "direction": "debit",
            "account_last4": CARD_LAST4,
            "institution": "HDFC Bank",
            "merchant": merchant,
            "counterparty": merchant,
            "occurred_on": "2026-11-23",
            "title": merchant.title(),
            "tags": [],
            "transaction_type": "expense",
            "confidence": 0.95,
        },
    )


def card_at_amazon_pay() -> Mail:
    """The card charge of the IRCTC payment, named by Amazon Pay's descriptor."""
    return card_charge(
        merchant="AMAZON PAY INDIA PRIVATE LIMITED",
        subject="Alert : Update on your HDFC Bank Credit Card",
        mail_id="hdfc-cc-amazonpay",
    )


def card_at_irctc() -> Mail:
    """The card charge of the IRCTC payment, named by the merchant itself."""
    return card_charge(
        merchant="IRCTC WEB",
        subject="Transaction alert for your HDFC Bank Credit Card",
        mail_id="hdfc-cc-irctc",
    )


def card_via_gateway() -> Mail:
    """The same amount on the card that day, named only by a payment gateway: it may
    be the IRCTC payment or another one, so nothing tells the two apart."""
    return card_charge(
        merchant="PAYU PAYMENTS PRIVATE LIMITED",
        subject="Card transaction alert from HDFC Bank",
        mail_id="hdfc-cc-payu",
    )


def card_at_another_payee() -> Mail:
    """The same amount on the card a day later, at a payee of its own (prod, Dec 2026:
    ₹2,000 to IRCTC from the balance asked if it repeated ₹2,000 at a hospital)."""
    mail = card_charge(
        merchant="MAX HEALTHCARE INST",
        subject="Card transaction alert from HDFC Bank",
        mail_id="hdfc-cc-hospital",
        day="24-11-2026",
        received=datetime(2026, 11, 24, 6, 0),
    )
    mail.llm["occurred_on"] = "2026-11-24"
    return mail


REFUND_SUBJECT = "Refund of ₹ 488.31 credited to your Amazon Pay balance"
REFUND_TEXT = (
    "Hi Ravi, The refund of ₹488.31 for your order from IRCTC APP. has been credited to your "
    "Amazon Pay balance. Transaction ID P04-8723952-0919961. Refund date Tuesday, 24 November, "
    "2026. View all transactions."
)

CASHBACK_SUBJECT = "₹ 25 cashback added to your Amazon Pay balance"
CASHBACK_TEXT = (
    "Hi Ravi, Cashback of ₹25 has been credited to your Amazon Pay balance for your payment to "
    "IRCTC APP. View all transactions."
)


def balance_refund() -> Mail:
    return Mail(
        id="amazonpay-refund-24nov",
        sender=AMAZON_PAY_SENDER,
        subject=REFUND_SUBJECT,
        dkim=AMAZON_PAY_DKIM,
        received=datetime(2026, 11, 24, 6, 0),
        body=REFUND_TEXT,
        llm={
            "kind": "bank_alert",
            "amount": "₹488.31",
            "direction": "credit",
            "merchant": "IRCTC APP.",
            "occurred_on": "2026-11-24",
            "reference_id": "P04-8723952-0919961",
            "title": "IRCTC refund",
            "transaction_type": "refund",
            "confidence": 0.9,
        },
    )


def balance_cashback() -> Mail:
    return Mail(
        id="amazonpay-cashback-24nov",
        sender=AMAZON_PAY_SENDER,
        subject=CASHBACK_SUBJECT,
        dkim=AMAZON_PAY_DKIM,
        received=datetime(2026, 11, 24, 7, 0),
        body=CASHBACK_TEXT,
        llm={
            "kind": "bank_alert",
            "amount": "₹25",
            "direction": "credit",
            "merchant": "Amazon Pay",
            "occurred_on": "2026-11-24",
            "title": "Amazon Pay cashback",
            "transaction_type": "refund",
            "confidence": 0.9,
        },
    )


def failed_payment() -> Mail:
    return Mail(
        id="amazonpay-failed",
        sender=AMAZON_PAY_SENDER,
        subject="Your payment of ₹ 488.31 to IRCTC APP. failed",
        dkim=AMAZON_PAY_DKIM,
        received=IRCTC_RECEIVED,
        body=(
            "Hi Ravi, Your payment to IRCTC APP. has failed. Paid to IRCTC APP. Amount "
            "₹488.31. Any amount debited will be refunded. View all transactions."
        ),
        llm={**IRCTC_ANSWER, "kind": "failed_or_declined"},
    )


def card_payment_mail() -> Mail:
    """Amazon Pay's mail for a payment it says a card paid: the card's alert books it."""
    return Mail(
        id="amazonpay-by-card",
        sender=AMAZON_PAY_SENDER,
        subject="Your payment of ₹ 1,250.00 to Swiggy was successful",
        dkim=AMAZON_PAY_DKIM,
        received=IRCTC_RECEIVED,
        body=(
            "Hi Ravi, Your payment to Swiggy was successful. Paid to Swiggy. Amount ₹1,250.00. "
            "Paid using HDFC Bank Credit Card ending 2210. Transaction ID P04-1111111-2222222."
        ),
        llm={
            **IRCTC_ANSWER,
            "kind": "card_alert",
            "amount": "₹1,250.00",
            "account_last4": "2210",
            "merchant": "Swiggy",
            "counterparty": "Swiggy",
            "reference_id": "P04-1111111-2222222",
            "title": "Swiggy order",
        },
    )


def spoofed_payment() -> Mail:
    """The same words, but no Amazon Pay signature: never believed."""
    return Mail(
        id="spoofed-amazonpay",
        sender=AMAZON_PAY_SENDER,
        subject="Your payment of ₹ 488.31 to IRCTC APP was successful",
        dkim="amazonpay-in.example.com",
        received=IRCTC_RECEIVED,
        body=IRCTC_PAYMENT_TEXT,
        llm=dict(IRCTC_ANSWER),
    )


class FakeLLM:
    """The extraction client, stubbed: replays each mail's recorded answer by subject."""

    model = "fake/extraction"

    def __init__(self, *mails: Mail):
        self.mails = list(mails)
        self.calls = 0

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.calls += 1
        for mail in sorted(self.mails, key=lambda m: len(m.subject), reverse=True):
            if f"Subject: {mail.subject}\n" in prompt:
                return response_model.model_validate(mail.llm)
        raise AssertionError("no recorded answer for this prompt")
