"""A top-up into the Amazon Pay balance is Moved, never Spent (#544 AC5).

Driven through ``own_money.classify``, the one seam the processor asks for every leg.
"""

from app.domains.finance.capture import own_money
from app.domains.finance.models import FinanceAccount

OWNER = "Test Owner"


def _account(id_, kind, institution, last4, name=None):
    return FinanceAccount(
        id=id_,
        name=name or f"{institution} {kind}",
        kind=kind,
        institution=institution,
        last4=last4,
    )


CARD = _account("card", "credit_card", "HDFC Bank", "2210")
BANK = _account("bank", "bank", "HDFC Bank", "9556")
AMAZON = _account("apay", "wallet", "Amazon Pay", None, name="Amazon Pay")
TAG = _account("tag", "wallet", "ICICI Bank", "5569", name="ICICI FASTag TG08BG5569")


def _flow(payee, *, account=CARD, owned=(CARD, BANK, AMAZON, TAG), body=None):
    return own_money.classify(
        side="debit",
        account=account,
        account_kind=account.kind,
        payees=[payee],
        body=body or f"Rs.500.00 debited at {payee}",
        owner_name=OWNER,
        owned=list(owned),
    )


def test_loading_the_amazon_pay_balance_is_a_transfer_to_the_wallet():
    for account in (CARD, BANK):
        for payee in (
            "AMAZON PAY ADD MONEY",
            "Add Money to Amazon Pay",
            "AMAZON PAY WALLET LOAD",
            "Amazon Pay balance",
            "APAY BALANCE",
        ):
            load = _flow(payee, account=account)
            assert load is not None and load.rule == "wallet_load", payee
            assert load.booking_type == "transfer", payee
            assert load.counter_account_id == "apay", payee


def test_the_alert_wording_alone_can_say_the_balance_was_loaded():
    load = _flow(None, body="Rs.500 debited from your card for Amazon Pay balance top-up")
    assert load is not None and load.counter_account_id == "apay"


def test_a_plain_amazon_pay_purchase_stays_spending():
    for payee in ("AMAZON PAY", "AMAZON PAY INDIA", "AMAZON PAY INDIA PRIVATE LIMITED"):
        assert _flow(payee) is None, payee


def test_without_a_live_amazon_pay_wallet_the_load_stays_spending():
    owned = (CARD, BANK, TAG)
    for payee in ("AMAZON PAY ADD MONEY", "Amazon Pay balance", "APAY BALANCE"):
        assert _flow(payee, owned=owned) is None, payee


def test_an_amazon_load_never_lands_on_another_wallet():
    paytm = _account("paytm", "wallet", None, None, name="Paytm Wallet")
    load = _flow("PAYTM WALLET ADD MONEY", owned=(CARD, AMAZON, paytm))
    assert load is not None and load.counter_account_id == "paytm"
    assert _flow("AMAZON PAY ADD MONEY", owned=(CARD, paytm)) is None
