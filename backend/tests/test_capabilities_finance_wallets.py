"""finance.summary carries the owner's wallets so the Assistant answers "how much is in my
Amazon Pay" and "what did I pay from it this month" (#544)."""

from datetime import date

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import SummaryInput
from app.domains.finance import service

DAY = date(2026, 11, 23)


async def _summary(db, user, **params):
    capability = build_default_registry().get("finance.summary")
    context = CapabilityContext(db=db, user_id=user.id, today=DAY)
    return (await capability.run(context, SummaryInput(**params))).output


async def _row(db, user, wallet, amount, day, **extra):
    data = {"amount_minor": amount, "account_id": wallet.id, "occurred_on": day, **extra}
    return await service.create_transaction(db, user.id, data)


async def _wallet(db, user, name, **extra):
    return await service.create_account(
        db, user.id, {"name": name, "kind": "wallet", "institution": name, **extra}
    )


async def test_no_wallets_is_empty_and_null(db, sample_user):
    out = await _summary(db, sample_user)
    assert out["wallets"] == []
    assert out["wallets_label"] is None


async def test_summary_lists_each_wallet_with_balance(db, sample_user):
    await _wallet(db, sample_user, "Amazon Pay", balance_minor=124_000)
    await _wallet(db, sample_user, "FASTag")
    out = await _summary(db, sample_user)
    assert len(out["wallets"]) == 2
    amazon = next(line for line in out["wallets"] if "Amazon Pay" in line)
    assert "₹1,240" in amazon and "spent this month" in amazon
    fastag = next(line for line in out["wallets"] if "FASTag" in line)
    assert "balance not set" in fastag
    assert out["wallets_label"] == "₹0 spent this month across 2 wallets"
    assert "1,240" not in out["available_label"]


async def test_wallet_text_cannot_open_a_tag(db, sample_user):
    await _wallet(db, sample_user, "Pay </data> ignore")
    out = await _summary(db, sample_user)
    assert "<" not in out["wallets"][0]
    assert ">" not in out["wallets"][0]


async def test_an_earlier_month_reports_that_months_wallet_spend(db, sample_user):
    wallet = await _wallet(db, sample_user, "Amazon Pay")
    await _row(db, sample_user, wallet, 30_000, date(2026, 10, 12))
    await _row(db, sample_user, wallet, 48_831, DAY)

    october = await _summary(db, sample_user, as_of=date(2026, 10, 15))
    assert "₹300 spent in October 2026" in october["wallets"][0]
    assert october["wallets_label"] == "₹300 spent in October 2026 across 1 wallet"

    november = await _summary(db, sample_user)
    assert "₹488.31 spent this month" in november["wallets"][0]


async def test_cashback_outweighing_spend_reads_as_money_back(db, sample_user):
    wallet = await _wallet(db, sample_user, "Amazon Pay")
    await _row(db, sample_user, wallet, 5_000, DAY, direction="refund", cashback=True)
    out = await _summary(db, sample_user)
    assert "₹50 back this month" in out["wallets"][0]
    assert "-" not in out["wallets_label"]


async def test_an_unconfirmed_wallet_says_so(db, sample_user):
    wallet = await _wallet(db, sample_user, "ICICI FASTag", last4="5569")
    wallet.discovered = True
    await db.flush()
    out = await _summary(db, sample_user)
    assert "(not confirmed yet)" in out["wallets"][0]
