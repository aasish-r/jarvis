"""Deterministic pre-triage and amount anchoring (#354): code decides before any model call.

Pure functions only. Triage settles mail that can never book (untrusted senders,
OTPs, statements, promo senders, mail with no money in it) with zero model calls;
anchoring ties each transaction verb to the one money figure it points at.
"""

import pytest

from app.domains.finance.capture import amounts, triage
from tests.domains import finance_email_corpus as corpus

# --- strict grouping ------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "minor"),
    [("1,23,456.78", 12_345_678), ("123,456.78", 12_345_678), ("12,34,567", 123_456_700)],
)
def test_strict_indian_and_western_grouping(text, minor):
    assert amounts.parse_amount_minor(text) == minor


@pytest.mark.parametrize("text", ["12,345,67", "5,00", "1,2345", "12,3456.00", "1,23,4567"])
def test_malformed_grouping_is_not_an_amount(text):
    assert amounts.parse_amount_minor(text) is None
    assert amounts.body_amounts(f"Rs {text} debited") == []


# --- anchoring --------------------------------------------------------------------


def test_each_verb_anchors_its_nearest_figure_and_direction():
    body = (
        "Rs.500.00 has been debited from a/c **4321 to VPA swiggy@ybl. "
        "Avl bal: INR 1,23,456.50. Credit limit for card INR 2,00,000."
    )
    anchoring = amounts.anchor(body)
    assert anchoring.figures == {50_000, 12_345_650, 20_000_000}
    assert anchoring.transaction == {50_000: {"debit"}}
    assert anchoring.direction_of(50_000) == "debit"
    assert 12_345_650 in anchoring.balance


def test_for_anchors_only_right_before_a_currency():
    anchored = amounts.anchor("Card ending 2210 used for Rs.3,883.00 at FUELS.")
    assert anchored.transaction == {388_300: {"neutral"}}
    loose = amounts.anchor("Thanks for shopping. Rs.3,883.00 at FUELS. Rs.20.00 fee.")
    assert loose.transaction == {}


def test_credit_phrases_anchor_as_credit():
    body = "Your A/C XXXXX7788 has a credit by NEFT of Rs 1,85,000.00. Avl Bal Rs 2,10,345.12"
    anchoring = amounts.anchor(body)
    assert anchoring.direction_of(18_500_000) == "credit"
    assert anchoring.balance == {21_034_512}


def test_foreign_percent_and_multiplier_figures_are_not_rupee_figures():
    figures = amounts.money_figures("USD 500.00 (INR 43,210.00). 10% off, 5x points, 20 pts.")
    assert [(f.value, f.foreign) for f in figures] == [(50_000, True), (4_321_000, False)]


# --- triage -----------------------------------------------------------------------


def _triage(email):
    return triage.triage(
        sender=email.sender, subject=email.subject, dkim_domain=email.dkim, body=email.body
    )


@pytest.mark.parametrize(
    "email",
    [email for email in corpus.ALL_EMAILS if email.expect.get("status") == "triaged"],
    ids=lambda email: email.id,
)
def test_the_corpus_triages_as_recorded(email):
    settled = _triage(email)
    assert settled is not None
    assert (settled.reason, settled.kind) == (email.expect["triage"], email.expect["kind"])


@pytest.mark.parametrize(
    "email",
    [email for email in corpus.ALL_EMAILS if email.expect.get("status") != "triaged"],
    ids=lambda email: email.id,
)
def test_everything_else_reaches_the_model(email):
    assert _triage(email) is None


def test_a_promo_sender_with_an_anchored_spend_still_reaches_the_model():
    assert _triage(corpus.HDFC_PROMO_SAYS_SPENT) is None
    assert triage.triage(
        sender="Groww Digest <digest@digest.groww.in>",
        subject="Weekly digest",
        dkim_domain="digest.groww.in",
        body="Your portfolio is worth ₹3,12,450.20 this week.",
    ) == triage.Triage("promo_sender", "promo")
    # A bank's own marketing subdomain can carry a real alert: with money in the
    # body it always reaches the model and the gate.
    assert (
        triage.triage(
            sender="HDFC <offers@mailers.hdfcbank.bank.in>",
            subject="Offer",
            dkim_domain="mailers.hdfcbank.bank.in",
            body="Get a loan of up to Rs 5,00,000 today.",
        )
        is None
    )


def test_a_never_seen_sender_never_reaches_the_model():
    settled = triage.triage(
        sender="New Bank <alerts@newbank.example>",
        subject="Debit alert",
        dkim_domain="newbank.example",
        body="Rs.500.00 debited from a/c XX1234.",
    )
    assert settled == triage.Triage("untrusted_sender", "other")


def test_share_of_the_corpus_triaged_out():
    settled = [_triage(email) for email in corpus.ALL_EMAILS]
    triaged = sum(1 for result in settled if result is not None)
    # 12 of 43 synthetic emails (28%) need no model call.
    assert (triaged, len(corpus.ALL_EMAILS)) == (12, 44)
