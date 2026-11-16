"""CAS email → holdings, end to end with the Gmail attachment fetch stubbed (#359).

Each case stores a CAS email exactly as the sync does (``evidence.store_email``
with its PDF attachment metadata), lets the extraction pass read it as a
``statement`` (recorded model answer), then runs the holdings import with a
fetcher that returns an in-test encrypted PDF. Assertions are on what the REST
surface shows: the holdings snapshot, and the CAS state in settings.
"""

from datetime import date, datetime

import pytest
from sqlalchemy import func, select

from app.core.models import User
from app.domains.finance.capture import cas_import, evidence, gmail_client, processor
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCasStatement,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceHolding, FinanceSettings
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


async def _set_password(client, password):
    response = await client.put("/api/finance/cas-password", json={"password": password})
    assert response.status_code == 200, response.text
    return response.json()


# --- Password ------------------------------------------------------------------


async def test_password_is_write_only_and_clearable(db, client, owner):
    settings = (await client.get("/api/finance/settings")).json()
    assert settings["cas_password_set"] is False
    assert settings["cas_status"] == "none"

    state = await _set_password(client, fx.PAN)
    assert state == {"cas_password_set": True, "cas_status": "none", "cas_statement_date": None}
    settings = (await client.get("/api/finance/settings")).json()
    assert settings["cas_password_set"] is True
    assert fx.PAN not in str(settings) and "password" not in {
        k for k in settings if k != "cas_password_set"
    }
    row = (await db.execute(select(FinanceSettings))).scalar_one()
    assert row.cas_password_encrypted and fx.PAN.encode() not in row.cas_password_encrypted
    # Saving other settings never touches the password.
    await client.put("/api/finance/settings", json={"payday_day": 1})
    assert (await client.get("/api/finance/settings")).json()["cas_password_set"] is True

    assert (await _set_password(client, None))["cas_password_set"] is False
    await _set_password(client, fx.PAN)
    assert (await _set_password(client, ""))["cas_password_set"] is False


# --- The import ----------------------------------------------------------------


async def test_needs_password_then_the_saved_password_imports_holdings(db, client, owner):
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1"))

    report = await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"needs_password": 1}
    settings = (await client.get("/api/finance/settings")).json()
    assert settings["cas_status"] == "needs_password"
    assert settings["cas_statement_date"] == "2026-11-10"
    assert (await client.get("/api/finance/holdings")).json()["holdings"] == []

    await _set_password(client, fx.PAN)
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
    settings = (await client.get("/api/finance/settings")).json()
    assert (settings["cas_status"], settings["cas_statement_date"]) == ("ok", "2026-10-31")


async def test_wrong_password_prompts_and_a_new_password_retries(db, client, owner):
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _set_password(client, "NOTMYPAN1")
    await _arrive(db, owner.id, _email("cas-1"))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await client.get("/api/finance/settings")).json()["cas_status"] == "wrong_password"
    # A wrong password is terminal until the owner changes it: no refetch.
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert len(fetcher.calls) == 1

    await _set_password(client, fx.PAN)
    assert (await _statement(db, owner.id, "cas-1")).status == "pending"
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await client.get("/api/finance/settings")).json()["cas_status"] == "ok"
    assert len((await client.get("/api/finance/holdings")).json()["holdings"]) == 7


async def test_a_newer_statement_replaces_and_an_older_one_is_ignored(db, client, owner):
    await _set_password(client, fx.PAN)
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
    await _set_password(client, fx.PAN)
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1"))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    await processor.run_after_sync(db, owner.id)  # the after-sync hook is a no-op now
    assert len(fetcher.calls) == 1
    assert (await db.execute(select(func.count(FinanceHolding.id)))).scalar_one() == 7
    assert (await db.execute(select(func.count(FinanceCasStatement.id)))).scalar_one() == 1


async def test_registrar_and_depository_folios_are_counted_once(db, client, owner):
    await _set_password(client, fx.PAN)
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
    await _set_password(client, fx.PAN)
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
    await _set_password(client, fx.PAN)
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
    assert (await client.get("/api/finance/settings")).json()["cas_status"] == "unreadable"


async def test_a_flaky_fetch_retries_then_fails_and_reauth_stops_the_pass(db, client, owner):
    await _set_password(client, fx.PAN)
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
    await _set_password(client, fx.PAN)  # the owner's password, not the other's
    fetcher = Fetcher({"att-theirs": fx.make_pdf(NOV_NSDL, password=fx.PAN)})
    await _arrive(db, other.id, _email("theirs"))
    report = await cas_import.process_statements(db, other.id, fetcher=fetcher)
    assert report.by_status == {"needs_password": 1}

    other_settings = FinanceSettings(user_id=other.id, payday_day=1, buffer_minor=0, currency="INR")
    other_settings.cas_password_encrypted = encrypt_secret(fx.PAN)
    db.add(other_settings)
    (await _statement(db, other.id, "theirs")).status = "pending"
    await db.commit()
    assert (await cas_import.process_statements(db, other.id, fetcher=fetcher)).by_status == {
        "ok": 1
    }

    mine = (await client.get("/api/finance/holdings")).json()
    assert mine == {"as_of": None, "total_value_minor": 0, "sources": [], "holdings": []}
    assert (await client.get("/api/finance/settings")).json()["cas_status"] == "none"
    # Running the owner's pass never touches the other owner's statement.
    assert (await cas_import.process_statements(db, owner.id, fetcher=fetcher)).by_status == {}


async def test_the_password_route_kicks_an_import(db, client, owner, monkeypatch):
    calls: list[str] = []

    async def fake_import(user_id):
        calls.append(user_id)

    monkeypatch.setattr(cas_import, "run_user_import", fake_import)
    await _set_password(client, fx.PAN)
    assert calls == [owner.id]
    await _set_password(client, None)
    assert calls == [owner.id]  # clearing never starts an import


async def test_statement_dates_outside_the_email_window_fall_back_to_the_email(db, client, owner):
    await _set_password(client, fx.PAN)
    stale = NOV_NSDL.replace("31-Oct-2026", "31-Oct-2016").replace("01-Oct-2026", "01-Oct-2016")
    fetcher = Fetcher({"att-cas-1": fx.make_pdf(stale, password=fx.PAN)})
    await _arrive(db, owner.id, _email("cas-1", received=datetime(2026, 11, 10, 6)))
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await _statement(db, owner.id, "cas-1")).as_of == date(2026, 11, 10)


async def test_unauthenticated_reads_are_refused(client):
    assert (await client.get("/api/finance/holdings")).status_code == 401
    assert (
        await client.put("/api/finance/cas-password", json={"password": "x"})
    ).status_code == 401


def test_extraction_schema_still_reads_statements():
    assert EmailExtraction.model_validate({"kind": "statement"}).kind == "statement"
