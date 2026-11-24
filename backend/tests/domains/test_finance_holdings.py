"""CAS email → holdings, end to end with the Gmail attachment fetch stubbed (#359).

Each case stores a CAS email exactly as the sync does (``evidence.store_email``
with its PDF attachment metadata), lets the extraction pass read it as a
``statement`` (recorded model answer), then runs the holdings import with a
fetcher that returns an in-test encrypted PDF. Assertions are on what the REST
surface shows: the holdings snapshot, and the CAS statements' status.
"""

from datetime import date, datetime

import pytest
from sqlalchemy import func, select

from app.core.models import User
from app.domains.finance.capture import cas_import, evidence, gmail_client, processor
from app.domains.finance.capture.cas import scope_of
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCasStatement,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceHolding
from app.domains.memory.private import set_private
from tests.domains import finance_cas_fixtures as fx

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret

NOV_NSDL = fx.NSDL_ECAS
SEP_NSDL = (
    fx.NSDL_ECAS.replace("01-Oct-2026 to 31-Oct-2026", "01-Sep-2026 to 30-Sep-2026")
    .replace("31-Oct-2026", "30-Sep-2026")
    .replace("25 0 0 25 2,850.50 71,262.50", "20 0 0 20 2,850.50 57,010.00")
)
DEC_CDSL = (
    fx.NSDL_ECAS.replace(
        "NSDL Consolidated Account Statement", "CDSL Consolidated Account Statement"
    )
    .replace("01-Oct-2026 to 31-Oct-2026", "01-Nov-2026 to 30-Nov-2026")
    .replace("31-Oct-2026", "30-Nov-2026")
    .replace("INE009A01021 INFOSYS LIMITED 40 0 0 40 1,612.35 64,494.00\n", "")
)


class StatementLLM:
    """The extraction-tier model reading every email as a statement."""

    model = "recorded/extraction"

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        return response_model.model_validate({"kind": "statement", "confidence": 0.9})


class Fetcher:
    """Stands in for ``gmail_client.fetch_attachment``: bytes per attachment id."""

    def __init__(self, pdfs: dict[str, bytes] | None = None):
        self.pdfs = dict(pdfs or {})
        self.calls: list[tuple[str, str, str, str]] = []
        self.errors: dict[str, Exception] = {}

    def __call__(self, token, message_id, attachment_id, *, part_id=""):
        self.calls.append((token, message_id, attachment_id, part_id))
        if attachment_id in self.errors:
            raise self.errors[attachment_id]
        return self.pdfs[attachment_id]


def _email(message_id: str, *, dkim="nsdl.co.in", received=datetime(2026, 11, 10, 6, 0), pdf=True):
    attachments = (
        (
            gmail_client.AttachmentMeta(
                attachment_id=f"att-{message_id}",
                filename="NSDL_CAS_OCT2026.PDF",
                size=120_000,
                mime="application/pdf",
                part_id="1",
            ),
        )
        if pdf
        else ()
    )
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender="NSDL e-CAS <nsdl-cas@nsdl.co.in>",
        subject="NSDL Consolidated Account Statement for October 2026",
        received_at=received,
        body_text="Please find attached your password-protected CAS.",
        dkim_domain=dkim,
        attachments=attachments,
    )


async def _connect(db, user_id: str) -> None:
    db.add(
        FinanceGmailConnection(
            user_id=user_id,
            email="owner@example.com",
            refresh_token_encrypted=encrypt_secret("refresh-token"),
            scopes="gmail.readonly",
            status="active",
            backfill_state="done",
        )
    )
    await db.commit()


async def _arrive(db, user_id: str, *emails) -> None:
    """Store and extract, as a Gmail sync followed by the extraction pass does."""
    for email in emails:
        await evidence.store_email(db, user_id, email)
    await db.commit()
    await processor.process_pending(db, user_id, llm=StatementLLM())


async def _owner(db, email="o@e.com"):
    user = User(email=email, password_hash="x", name="Owner")
    db.add(user)
    await db.commit()
    return user


@pytest.fixture(autouse=True)
def _no_background_import(monkeypatch):
    """The password route's background import opens the app's own database;
    tests run the pass inline instead."""

    async def inline_only(user_id):
        return None

    monkeypatch.setattr(cas_import, "run_user_import", inline_only)


@pytest.fixture
async def owner(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "money@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    user = await db.get(User, body["user"]["id"])
    await _connect(db, user.id)
    return user


async def _statement(db, user_id, message_id) -> FinanceCasStatement:
    record = (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.external_message_id == message_id,
            )
        )
    ).scalar_one()
    return (
        await db.execute(
            select(FinanceCasStatement).where(FinanceCasStatement.source_record_id == record.id)
        )
    ).scalar_one()


async def _set_password(db, user_id, password, scope="depository"):
    """Save (or clear) a scope's CAS password as a private fact, as the bell's answer does."""
    saved = await cas_import.set_password(db, user_id, scope, password)
    await db.commit()
    return saved


async def _cas(db, user_id, scope="depository") -> dict:
    """The newest visible statement of a scope: its status and valuation date."""
    rows = (
        (
            await db.execute(
                select(FinanceCasStatement)
                .where(
                    FinanceCasStatement.user_id == user_id,
                    FinanceCasStatement.status.in_(
                        ("pending", "needs_password", "wrong_password", "unreadable", "ok")
                    ),
                )
                .order_by(FinanceCasStatement.received_at.desc())
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        if scope_of(row.cas_kind) == scope:
            day = row.as_of or (row.received_at.date() if row.received_at else None)
            return {"status": row.status, "statement_date": day}
    return {"status": "none", "statement_date": None}


# --- Password ------------------------------------------------------------------


# --- The import ----------------------------------------------------------------


async def test_needs_password_then_the_saved_password_imports_holdings(db, client, owner):
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1"))

    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"needs_password": 1}
    state = await _cas(db, owner.id)
    assert (state["status"], state["statement_date"]) == ("needs_password", date(2026, 11, 10))
    assert (await _cas(db, owner.id, "rta"))["status"] == "none"
    assert (await client.get("/api/finance/holdings")).json()["holdings"] == []

    await _set_password(db, owner.id, fx.PAN)
    # The route schedules this in the background; run it inline here.
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"ok": 1}
    assert fetcher.calls[-1] == ("refresh-token", "cas-1", "att-cas-1", "1")

    snapshot = (await client.get("/api/finance/holdings")).json()
    assert snapshot["as_of"] == "2026-10-31"
    assert snapshot["total_value_minor"] == 72_783_375
    assert snapshot["sources"] == [{"kind": "nsdl", "as_of": "2026-10-31"}]
    by_isin = {row["isin"]: row for row in snapshot["holdings"]}
    assert by_isin["INF179K01VC4"]["units"] == "102.702"
    assert by_isin["INF179K01VC4"]["kind"] == "mutual_fund"
    assert by_isin["INE002A01018"] == {
        **by_isin["INE002A01018"],
        "name": "RELIANCE INDUSTRIES LIMITED",
        "kind": "equity",
        "units": "25",
        "value_minor": 7_126_250,
        "as_of": "2026-10-31",
        "source_kind": "nsdl",
    }
    # Grouped by kind: equities first, then ETFs, funds, bonds.
    kinds = [row["kind"] for row in snapshot["holdings"]]
    assert kinds == sorted(kinds, key=["equity", "etf", "mutual_fund", "bond", "other"].index)
    depository = await _cas(db, owner.id)
    assert (depository["status"], depository["statement_date"]) == ("ok", date(2026, 10, 31))


async def test_wrong_password_prompts_and_a_new_password_retries(db, client, owner):
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _set_password(db, owner.id, "NOTMYPAN1")
    await _arrive(db, owner.id, _email("cas-1"))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await _cas(db, owner.id))["status"] == "wrong_password"
    # A wrong password is terminal until the owner changes it: no refetch.
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert len(fetcher.calls) == 1

    await _set_password(db, owner.id, fx.PAN)
    assert (await _statement(db, owner.id, "cas-1")).status == "pending"
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await _cas(db, owner.id))["status"] == "ok"
    assert len((await client.get("/api/finance/holdings")).json()["holdings"]) == 7


async def test_a_newer_statement_replaces_and_an_older_one_is_ignored(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher(
        {
            "att-oct": fx.make_pdf(NOV_NSDL, password=fx.PAN),
            "att-nov": fx.make_pdf(DEC_CDSL, password=fx.PAN),
            "att-sep": fx.make_pdf(SEP_NSDL, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, _email("oct", received=datetime(2026, 11, 10)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert len((await client.get("/api/finance/holdings")).json()["holdings"]) == 7

    # The CDSL statement for November covers the same PAN: it replaces NSDL's.
    await _arrive(
        db, owner.id, _email("nov", dkim="cdslstatement.com", received=datetime(2026, 12, 8))
    )
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"ok": 1}
    snapshot = (await client.get("/api/finance/holdings")).json()
    assert snapshot["as_of"] == "2026-11-30"
    assert snapshot["sources"] == [{"kind": "cdsl", "as_of": "2026-11-30"}]
    assert "INE009A01021" not in {row["isin"] for row in snapshot["holdings"]}  # sold
    assert len(snapshot["holdings"]) == 6
    assert (await _statement(db, owner.id, "oct")).status == "superseded"

    # An older September statement arriving late changes nothing.
    await _arrive(db, owner.id, _email("sep", received=datetime(2026, 10, 9)))
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"superseded": 1}
    assert (await client.get("/api/finance/holdings")).json() == snapshot
    count = (await db.execute(select(func.count(FinanceHolding.id)))).scalar_one()
    assert count == 6


async def test_the_import_is_idempotent_per_email(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1"))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    await processor.run_after_sync(db, owner.id)  # the after-sync hook is a no-op now
    assert len(fetcher.calls) == 1
    assert (await db.execute(select(func.count(FinanceHolding.id)))).scalar_one() == 7
    assert (await db.execute(select(func.count(FinanceCasStatement.id)))).scalar_one() == 1


async def test_registrar_and_depository_folios_are_counted_once(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher(
        {
            "att-nsdl": fx.make_pdf(NOV_NSDL, password=fx.PAN),
            "att-cams": fx.make_pdf(fx.CAMS_CAS, password=fx.PAN),
        }
    )
    await _arrive(
        db,
        owner.id,
        _email("nsdl", received=datetime(2026, 11, 10)),
        _email("cams", dkim="camsonline.com", received=datetime(2026, 11, 11)),
    )
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"ok": 2}
    snapshot = (await client.get("/api/finance/holdings")).json()
    # Both statements list the HDFC and Axis folios; each is counted once.
    assert len(snapshot["holdings"]) == 7
    assert snapshot["total_value_minor"] == 72_783_375
    assert {source["kind"] for source in snapshot["sources"]} == {"nsdl", "cams"}
    # Same valuation date: the later email (CAMS) supplies the shared folios.
    hdfc = next(row for row in snapshot["holdings"] if row["isin"] == "INF179K01VC4")
    assert (hdfc["source_kind"], hdfc["name"]) == (
        "cams",
        "HDFC Flexi Cap Fund - Direct Plan - Growth",
    )


async def test_only_trusted_cas_senders_with_a_pdf_are_imported(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher({"att-spoof": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(
        db,
        owner.id,
        _email("spoof", dkim="nsdl.co.in.evil.com"),
        _email("unsigned", dkim=None),
        _email("bank", dkim="hdfcbank.net"),
        _email("nopdf", pdf=False),
    )
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.discovered == 0
    assert fetcher.calls == []
    assert (await db.execute(select(func.count(FinanceCasStatement.id)))).scalar_one() == 0


async def test_an_attachment_that_is_not_a_cas_changes_nothing(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher(
        {
            "att-good": fx.make_pdf(NOV_NSDL, password=fx.PAN),
            "att-letter": fx.make_pdf("Dear investor, our offices are closed.", password=fx.PAN),
            "att-odd": fx.make_pdf(
                "Consolidated Account Statement\nas on 30-Nov-2026\nnothing tabular here",
                password=fx.PAN,
            ),
        }
    )
    await _arrive(db, owner.id, _email("good", received=datetime(2026, 11, 10)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    before = (await client.get("/api/finance/holdings")).json()

    await _arrive(
        db,
        owner.id,
        _email("letter", received=datetime(2026, 12, 1)),
        _email("odd", received=datetime(2026, 12, 2)),
    )
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"not_cas": 1, "unreadable": 1}
    assert (await client.get("/api/finance/holdings")).json() == before
    assert (await _cas(db, owner.id))["status"] == "unreadable"


async def test_a_flaky_fetch_retries_then_fails_and_reauth_stops_the_pass(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher()
    fetcher.errors["att-cas-1"] = gmail_client.GmailCaptureError("HTTP 500")
    await _arrive(db, owner.id, _email("cas-1"))
    for _ in range(cas_import.MAX_ATTEMPTS):
        await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await _statement(db, owner.id, "cas-1")).status == "failed"

    fetcher.errors["att-cas-2"] = gmail_client.GmailReauthRequired("invalid_grant")
    await _arrive(db, owner.id, _email("cas-2", received=datetime(2026, 11, 12)))
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.status == "reauth_required"
    statement = await _statement(db, owner.id, "cas-2")
    assert (statement.status, statement.attempts) == ("pending", 0)


async def test_holdings_and_passwords_are_owner_scoped(db, client, owner):
    other = await _owner(db, "other@e.com")
    await _connect(db, other.id)
    await _set_password(db, owner.id, fx.PAN)  # the owner's password, not the other's
    fetcher = Fetcher({"att-theirs": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, other.id, _email("theirs"))
    report = await cas_import.process_statements(db, other.id, fetcher=fetcher)
    assert report.by_status == {"needs_password": 1}

    # The other owner's own saved CAS password (a private fact, #543) opens it.
    await set_private(db, other.id, "statement_password", "cas:depository", fx.PAN)
    (await _statement(db, other.id, "theirs")).status = "pending"
    await db.commit()
    assert (await cas_import.process_statements(db, other.id, fetcher=fetcher)).by_status == {
        "ok": 1
    }

    mine = (await client.get("/api/finance/holdings")).json()
    assert mine == {"as_of": None, "total_value_minor": 0, "sources": [], "holdings": []}
    assert (await _cas(db, owner.id))["status"] == "none"
    # Running the owner's pass never touches the other owner's statement.
    assert (await cas_import.process_statements(db, owner.id, fetcher=fetcher)).by_status == {}


async def test_statement_dates_outside_the_email_window_fall_back_to_the_email(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    stale = NOV_NSDL.replace("31-Oct-2026", "31-Oct-2016").replace("01-Oct-2026", "01-Oct-2016")
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(stale, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1", received=datetime(2026, 11, 10, 6)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await _statement(db, owner.id, "cas-1")).as_of == date(2026, 11, 10)


async def test_unauthenticated_reads_are_refused(client):
    assert (await client.get("/api/finance/holdings")).status_code == 401


def test_extraction_schema_still_reads_statements():
    assert EmailExtraction.model_validate({"kind": "statement"}).kind == "statement"


# --- Review fixes: scopes, partial statements, passwords, bounds ----------------

RTA_PASSWORD = "My Cams Pass 1"  # synthetic, with spaces  # pragma: allowlist secret
OLD_CAMS = (
    fx.CAMS_CAS.replace("31-Oct-2026", "30-Sep-2026")
    .replace("01-Apr-2026 To 30-Sep-2026", "01-Apr-2026 To 30-Sep-2026")
    # A folio redeemed since September still shows in this older statement.
    .replace(
        "Closing Unit Balance: 0.000 NAV on 30-Sep-2026: INR 3,800.12 Total Cost Value: 0.00 "
        "Market Value on 30-Sep-2026: INR 0.00",
        "Closing Unit Balance: 10.000 NAV on 30-Sep-2026: INR 3,800.12 Total Cost Value: "
        "38,000.00 Market Value on 30-Sep-2026: INR 38,001.20",
    )
)
DEC_CAMS = fx.CAMS_CAS.replace("31-Oct-2026", "30-Nov-2026").replace(
    "01-Apr-2026 To 30-Nov-2026", "01-Apr-2026 To 30-Nov-2026"
)


def _rta_email(message_id, *, received):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender="CAMS <donotreply@camsonline.com>",
        subject="Consolidated Account Statement - CAMS",
        received_at=received,
        body_text="Your CAS is attached.",
        dkim_domain="camsonline.com",
        attachments=(
            gmail_client.AttachmentMeta(
                attachment_id=f"att-{message_id}",
                filename="CAS_01042026-31102026.pdf",
                size=90_000,
                mime="application/pdf",
                part_id="1",
            ),
        ),
    )


async def _snapshot(client):
    return (await client.get("/api/finance/holdings")).json()


async def test_a_newer_depository_cas_covers_every_folio_so_registrar_rows_drop(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher(
        {
            "att-cams": fx.make_pdf(OLD_CAMS, password=fx.PAN),
            "att-nsdl": fx.make_pdf(NOV_NSDL, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, _rta_email("cams", received=datetime(2026, 10, 9)))
    await _arrive(db, owner.id, _email("nsdl", received=datetime(2026, 11, 10)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    snapshot = await _snapshot(client)
    # The Franklin folio redeemed since September (only in the old CAMS) is gone.
    assert "INF090I01JR0" not in {row["isin"] for row in snapshot["holdings"]}
    assert {row["source_kind"] for row in snapshot["holdings"]} == {"nsdl"}
    assert snapshot["total_value_minor"] == 72_783_375


async def test_a_newer_registrar_cas_replaces_only_the_depository_folio_section(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher(
        {
            "att-nsdl": fx.make_pdf(NOV_NSDL, password=fx.PAN),
            "att-cams": fx.make_pdf(DEC_CAMS, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, _email("nsdl", received=datetime(2026, 11, 10)))
    await _arrive(db, owner.id, _rta_email("cams", received=datetime(2026, 12, 9)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    snapshot = await _snapshot(client)
    by_isin = {row["isin"]: row["source_kind"] for row in snapshot["holdings"]}
    assert by_isin["INE002A01018"] == "nsdl"  # demat rows stay
    assert by_isin["INF179K01VC4"] == by_isin["INF846K01EW2"] == "cams"
    assert len(snapshot["holdings"]) == 7  # each folio once


async def test_a_partial_statement_that_drops_most_rows_is_suspect(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    partial = (
        DEC_CDSL.replace("Statement for the period", "Statement for the selected AMCs, period")
        .replace("INE002A01018 RELIANCE INDUSTRIES LIMITED 25 0 0 25 2,850.50 71,262.50\n", "")
        .replace("INF204KB14I2 NIPPON INDIA ETF NIFTY BEES 500 500 268.45 1,34,225.00\n", "")
        .replace("IN0020230085 SGB 2.50% 2031 SR-IV 10 10 6,049.30 60,493.00\n", "")
        .replace("INE040A01034 HDFC BANK LIMITED 30 0 0 30 1,712.40 51,372.00\n", "")
    )
    fetcher = Fetcher(
        {
            "att-oct": fx.make_pdf(NOV_NSDL, password=fx.PAN),
            "att-partial": fx.make_pdf(partial, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, _email("oct", received=datetime(2026, 11, 10)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    before = await _snapshot(client)
    await _arrive(db, owner.id, _email("partial", received=datetime(2026, 12, 8)))
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"suspect": 1}
    assert await _snapshot(client) == before
    # Nothing alarming for the owner: the state still reads as the last good one.
    assert (await _cas(db, owner.id))["status"] == "ok"


async def test_a_whole_pan_statement_with_fewer_rows_still_replaces(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    sold = DEC_CDSL.replace(
        "INE002A01018 RELIANCE INDUSTRIES LIMITED 25 0 0 25 2,850.50 71,262.50\n", ""
    ).replace("INF204KB14I2 NIPPON INDIA ETF NIFTY BEES 500 500 268.45 1,34,225.00\n", "")
    fetcher = Fetcher(
        {
            "att-oct": fx.make_pdf(NOV_NSDL, password=fx.PAN),
            "att-sold": fx.make_pdf(sold, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, _email("oct", received=datetime(2026, 11, 10)))
    await _arrive(db, owner.id, _email("sold", received=datetime(2026, 12, 8)))
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"ok": 1, "superseded": 1}
    assert len((await _snapshot(client))["holdings"]) == 4


async def test_each_scope_uses_its_own_password_kept_exactly(db, client, owner):
    assert await _set_password(db, owner.id, RTA_PASSWORD, scope="rta")
    fetcher = Fetcher(
        {
            "att-cams": fx.make_pdf(fx.CAMS_CAS, password=RTA_PASSWORD),
            "att-nsdl": fx.make_pdf(NOV_NSDL, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, _rta_email("cams", received=datetime(2026, 11, 11)))
    await _arrive(db, owner.id, _email("nsdl", received=datetime(2026, 11, 10)))
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    # The registrar password (spaces and all) opens CAMS; it does not open the
    # NSDL statement, whose own password is missing: that asks for it.
    assert report.by_status == {"ok": 1, "needs_password": 1}
    assert ((await _cas(db, owner.id, "rta"))["status"], (await _cas(db, owner.id))["status"]) == (
        "ok",
        "needs_password",
    )

    await _set_password(db, owner.id, f"  {fx.PAN.lower()} ")  # the PAN, typed loosely
    assert (await cas_import.process_statements(db, owner.id, fetcher=fetcher)).by_status == {
        "ok": 1
    }


async def test_a_statement_tries_the_other_scopes_password_too(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)  # only the depository one is saved
    fetcher = Fetcher({"att-cams": fx.make_pdf(fx.CAMS_CAS, password=fx.PAN)})
    await _arrive(db, owner.id, _rta_email("cams", received=datetime(2026, 11, 11)))
    assert (await cas_import.process_statements(db, owner.id, fetcher=fetcher)).by_status == {
        "ok": 1
    }


async def test_a_pdf_with_only_an_owner_password_opens_without_one(db, client, owner):
    from io import BytesIO  # noqa: PLC0415

    from pypdf import PdfReader, PdfWriter  # noqa: PLC0415

    writer = PdfWriter(clone_from=PdfReader(BytesIO(fx.make_pdf(NOV_NSDL))))
    owner_only = "owner-only"  # pragma: allowlist secret
    writer.encrypt(user_password="", owner_password=owner_only, algorithm="AES-256")
    out = BytesIO()
    writer.write(out)
    fetcher = Fetcher({"att-cas-1": out.getvalue()})
    await _arrive(db, owner.id, _email("cas-1"))
    assert (await cas_import.process_statements(db, owner.id, fetcher=fetcher)).by_status == {
        "ok": 1
    }


async def test_the_attachment_that_reads_as_a_cas_wins(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    email = _email("two")
    email = gmail_client.FetchedEmail(
        **{
            **email.__dict__,
            "attachments": (
                gmail_client.AttachmentMeta("att-cover", "Cover.pdf", 9, "application/pdf", "1"),
                gmail_client.AttachmentMeta("att-two", "CAS.pdf", 9, "application/pdf", "2"),
            ),
        }
    )
    fetcher = Fetcher(
        {
            "att-cover": fx.make_pdf("Dear investor, a note about your statement."),
            "att-two": fx.make_pdf(NOV_NSDL, password=fx.PAN),
        }
    )
    await _arrive(db, owner.id, email)
    assert (await cas_import.process_statements(db, owner.id, fetcher=fetcher)).by_status == {
        "ok": 1
    }


async def test_the_email_pass_statement_hook_queues_a_cas(db, client, owner):
    # #354's pass (triage or the model) routes the statement to
    # processor.handle_statement, which queues it without any network call.
    await _arrive(db, owner.id, _email("hooked"))
    statement = await _statement(db, owner.id, "hooked")
    assert (statement.status, statement.cas_kind) == ("pending", "nsdl")
    # A second routing of the same record never queues it twice.
    record = await db.get(FinanceSourceRecord, statement.source_record_id)
    assert not await cas_import.register(db, owner.id, record)


def _notice(message_id: str, *, sender: str, subject: str, filename: str, dkim="nsdl.com"):
    """A PDF a CAS signer sends that is not a CAS (prod, Nov 2026: an NSDL e-voting
    notice and a Protean NPS statement waited on the depository CAS password)."""
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender=sender,
        subject=subject,
        received_at=datetime(2026, 8, 17, 11, 0),
        body_text="Please find the notice attached.",
        dkim_domain=dkim,
        attachments=(
            gmail_client.AttachmentMeta(
                attachment_id=f"att-{message_id}",
                filename=filename,
                size=10_000,
                mime="application/pdf",
                part_id="1",
            ),
        ),
    )


EVOTING = {
    "sender": "evoting@nsdl.com",
    "subject": "NCLT-Convened Meeting of Secured Creditors of UGRO Capital Limited",
    "filename": "40421_1220451_141007_INE583D00001_eVoting.pdf",
}
NPS = {
    "sender": "Protean NPS Statement <nps-statements@mailer.proteantech.in>",
    "subject": "Monthly Transaction Statement of your NPS account for May 2026",
    "filename": "1114285675_May2026.pdf",
    "dkim": "mailer.nsdl.co.in",
}


@pytest.mark.parametrize("notice", [EVOTING, NPS], ids=["evoting", "nps"])
async def test_a_pdf_from_a_cas_signer_that_is_not_a_cas_is_never_queued(db, client, owner, notice):
    # The model reads it as a statement; only a subject or file name that says CAS counts.
    await _arrive(db, owner.id, _notice("notice", **notice))
    report = await cas_import.process_statements(db, owner.id, fetcher=Fetcher())
    assert report.discovered == 0
    count = await db.scalar(
        select(func.count())
        .select_from(FinanceCasStatement)
        .where(FinanceCasStatement.user_id == owner.id)
    )
    assert count == 0


async def test_a_queued_non_cas_stops_waiting_and_its_bell_item_clears(db, client, owner):
    from app.domains.finance import statement_bell  # noqa: PLC0415
    from app.domains.finance.capture.unlock_contract import (  # noqa: PLC0415
        WaitingOnPassword,
        dump_waiting_on,
    )
    from app.domains.suggestions.models import Suggestion  # noqa: PLC0415

    uid = owner.id

    await evidence.store_email(db, uid, _notice("evoting", **EVOTING))
    await db.flush()
    record = (
        await db.execute(
            select(FinanceSourceRecord).where(FinanceSourceRecord.external_message_id == "evoting")
        )
    ).scalar_one()
    # Queued under the old rule, locked, and asking in the bell.
    row = FinanceCasStatement(
        user_id=uid,
        source_record_id=record.id,
        cas_kind="nsdl",
        status="wrong_password",
        waiting_on=dump_waiting_on(WaitingOnPassword(cas_scope="cas:depository")),
    )
    db.add(row)
    await db.flush()
    row_id = row.id
    await statement_bell.sync_statement_password_bell(db, uid)
    await db.commit()

    async def pending_items():
        return (
            (
                await db.execute(
                    select(Suggestion).where(
                        Suggestion.user_id == uid,
                        Suggestion.type == "statement_unlock",
                        Suggestion.status == "pending",
                    )
                )
            )
            .scalars()
            .all()
        )

    assert len(await pending_items()) == 1

    await cas_import.process_statements(db, uid, fetcher=Fetcher())
    db.expire_all()

    row = await db.get(FinanceCasStatement, row_id)
    assert (row.status, row.waiting_on) == ("not_cas", None)
    assert await pending_items() == []


async def test_discovery_does_not_wait_for_the_extraction_pass(db, client, owner):
    await evidence.store_email(db, owner.id, _email("unread"))
    await db.commit()  # still parse_state=pending: the model has not read it
    report = await cas_import.process_statements(db, owner.id, fetcher=Fetcher())
    assert report.discovered == 1


async def test_a_slow_pdf_times_out_as_unreadable_and_the_pass_is_bounded(
    db, client, owner, monkeypatch
):
    import time as clock  # noqa: PLC0415

    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher(
        {f"att-{name}": fx.make_pdf(NOV_NSDL, password=fx.PAN) for name in ("a", "b")}
    )

    def slow(data, candidates):
        clock.sleep(0.3)
        raise AssertionError("never reached")

    monkeypatch.setattr(cas_import, "_open_and_parse", slow)
    monkeypatch.setattr(cas_import, "PDF_TIMEOUT_SECONDS", 0.05)
    await _arrive(
        db,
        owner.id,
        _email("a", received=datetime(2026, 11, 10)),
        _email("b", received=datetime(2026, 11, 9)),
    )
    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher, budget_seconds=0.0)
    # The first statement timed out; the spent budget left the second pending.
    assert (report.status, report.by_status) == ("budget", {"unreadable": 1})
    assert (await _statement(db, owner.id, "b")).status == "pending"


async def test_requeue_reapplies_without_hiding_the_snapshot(db, client, owner):
    await _set_password(db, owner.id, fx.PAN)
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1"))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    before = await _snapshot(client)
    assert await cas_import.requeue(db, owner.id) == 1
    await db.commit()
    assert (await _statement(db, owner.id, "cas-1")).status == "pending"
    assert await _snapshot(client) == before  # still shown while it waits
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)

    def without_ids(snapshot):
        rows = [{k: v for k, v in row.items() if k != "id"} for row in snapshot["holdings"]]
        return {**snapshot, "holdings": rows}

    assert without_ids(await _snapshot(client)) == without_ids(before)
    assert (await _statement(db, owner.id, "cas-1")).status == "ok"
    assert len(fetcher.calls) == 2
