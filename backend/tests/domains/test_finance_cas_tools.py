"""``tools cas-check`` / ``cas-requeue`` (#359): counts only, read-only."""

import json
import re
from datetime import datetime

from sqlalchemy import select

from app.core.models import User
from app.domains.finance.capture import cas_import, cas_tools, evidence, gmail_client, tools
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.models import FinanceCasStatement, FinanceGmailConnection
from tests.domains import finance_cas_fixtures as fx


class Fetcher:
    def __init__(self, pdfs):
        self.pdfs = pdfs

    def __call__(self, token, message_id, attachment_id, *, part_id=""):
        return self.pdfs[attachment_id]


def _email(message_id, *, dkim, received):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender=f"CAS <cas@{dkim or 'nsdl.co.in'}>",
        subject="Consolidated Account Statement",
        received_at=received,
        body_text="Attached.",
        dkim_domain=dkim,
        attachments=(
            gmail_client.AttachmentMeta(f"att-{message_id}", "CAS.pdf", 9, "application/pdf", "1"),
        ),
    )


async def _setup(db):
    user = User(email="o@e.com", password_hash="x", name="Owner")
    db.add(user)
    await db.flush()
    db.add(
        FinanceGmailConnection(
            user_id=user.id,
            email="o@example.com",
            refresh_token_encrypted=encrypt_secret("t"),
            scopes="gmail.readonly",
            status="active",
            backfill_state="done",
        )
    )
    for email in (
        _email("nsdl", dkim="nsdl.co.in", received=datetime(2026, 11, 10)),
        _email("cams", dkim="camsonline.com", received=datetime(2026, 11, 11)),
        _email("spoof", dkim=None, received=datetime(2026, 11, 12)),
    ):
        await evidence.store_email(db, user.id, email)
    await cas_import.set_password(db, user.id, "depository", fx.PAN)
    await db.commit()
    fetcher = Fetcher(
        {
            "att-nsdl": fx.make_pdf(fx.NSDL_MESSY, password=fx.PAN),
            "att-cams": fx.make_pdf(fx.CAMS_MESSY, password=fx.PAN),
        }
    )
    await cas_import.process_statements(db, user.id, fetcher=fetcher)
    return user, fetcher


async def test_cas_check_reports_counts_and_never_content(db):
    user, fetcher = await _setup(db)
    statuses_before = sorted((await db.execute(select(FinanceCasStatement.status))).scalars().all())
    result = await cas_tools.cas_check(db, user.id, shape=True, fetcher=fetcher)

    senders = {row["dkim_domain"]: row for row in result["senders"]}
    assert senders["nsdl.co.in"]["trusted"] and senders["nsdl.co.in"]["statements"] == 1
    untrusted = next(row for row in result["senders"] if not row["trusted"])
    assert untrusted["dkim_domain"].startswith("(no DKIM") and untrusted["statements"] == 0

    cams, nsdl = result["statements"]  # newest first
    assert (nsdl["cas_kind"], nsdl["layout"], nsdl["opened_with"]) == (
        "nsdl",
        "depository",
        "depository",
    )
    assert nsdl["encrypted"] and nsdl["pages"] >= 1 and nsdl["chars"] > 0
    assert nsdl["as_of_month"] == "2026-10" and nsdl["whole_pan"]
    assert (nsdl["isin_tokens"], nsdl["isin_valid"], nsdl["holdings"]) == (6, 6, 6)
    assert nsdl["by_section"]["mf_folio"] == {"parsed": 4}
    assert nsdl["by_kind"] == {"equity": 2, "mutual_fund": 4}
    assert nsdl["from_continuation_lines"] >= 3
    assert nsdl["total_check"] == "match"
    assert nsdl["trailing_tokens"]["X"] == 1  # the NA return
    assert all(re.fullmatch(r"(ok|NO|redeemed) [a-z_]+: [IWCRNX$\- …]+", s) for s in nsdl["shape"])
    assert cams["by_section"]["rta"] == {"parsed": 2, "redeemed": 1}
    assert cams["total_check"] == "match"
    assert result["cross_scope"] == {"isins_in_both": 2, "unmatched_folio_keys": 0}
    assert result["passwords_set"] == ["depository"]

    # Counts only: no value, name, ISIN, folio or PAN anywhere in the output.
    dumped = json.dumps(result)
    for secret in (
        "INF179K01VC4",
        "HDFC",
        "RELIANCE",
        "12345678",
        "1,90,022.78",
        "19002278",
        fx.PAN,
    ):
        assert secret not in dumped
    # Read-only.
    statuses_after = sorted((await db.execute(select(FinanceCasStatement.status))).scalars().all())
    assert statuses_after == statuses_before


async def test_cas_requeue_resets_read_statements(db):
    user, _ = await _setup(db)
    assert await cas_tools.cas_requeue(db, user.id) == {"requeued": 2}
    statuses = (await db.execute(select(FinanceCasStatement.status))).scalars().all()
    assert set(statuses) == {"pending"}


def test_the_cli_knows_both_commands():
    parser = tools._parser()
    args = parser.parse_args(["cas-check", "--user-email", "o@e.com", "--shape", "--limit", "3"])
    assert (args.command, args.shape, args.limit) == ("cas-check", True, 3)
    assert parser.parse_args(["cas-requeue", "--user-email", "o@e.com"]).command == "cas-requeue"
