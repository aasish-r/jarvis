"""Lender loan reports -> the loan account's figures (#541, ADR-0057).

The card-statement pass (``card_statements``) step for step, with one model read in
place of a per-issuer parser:

1. **Queue.** Gmail evidence DKIM-signed by a bank or a trusted lender
   (``trust.loan_signer``), carrying a PDF named like a loan report
   (``triage.looks_like_loan_report``) and not a card statement, gets one
   ``finance_loan_reports`` row (``pending``) from the email pass's statement hook
   (:func:`register`) or from :func:`discover`. One row per evidence record: the row
   is the cache, so a record is read at most once (``attempts`` caps retries).
2. **Read, then commit.** Pending rows (newest first) and the owner's private facts
   are read and the candidate passwords built in memory (``unlock.prepare``), before
   any network call; the transaction commits first. A pending row
   whose lender already has an ``ok`` report received later is ``superseded`` here,
   with no fetch and no model call.
3. **Fetch** each PDF, **open** it in a thread under a timeout, then **one model call**
   (``loan_reader``) reads the text and code grounds every figure. The bytes and the
   text are discarded; only grounded figures are written.
4. **Apply.** The account is the signer's (never the model's lender name), keyed by
   the last four of the grounded account reference, discovered if new, confirmed by
   the lender's own report unless the digits are another kind's. The newest report by
   ``(as_of, received_at)`` owns the account: it sets ``balance_minor`` to the
   outstanding; an older one is ``superseded`` and changes nothing.

**Passwords** come from the statement unlock resolver (``unlock``, #543): the format
remembered on the loan, the lender's verified formats (``recipes.LENDER_SEED``, then
learned or researched ones), the common fallback (``recipes.FALLBACK_SEED``),
researched candidates, then the loan's own private ``statement_password``, built from
the owner's private facts and the account number in the subject or filename. On a
miss the lender's format may be looked up on the web once (the same bytes are
retried). Only the id of the format that opened it is stored on the loan account.
When nothing opens it the row waits as ``needs_password`` (``wrong_password`` when
the typed one fails) with a ``waiting_on`` the bell mirrors.

Nothing here logs a body, a figure, a private fact or a password.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from datetime import time as dt_time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import telemetry
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import LLMCall
from app.domains.finance import service as finance_service
from app.domains.finance.capture import (
    accounts,
    card_statements,
    cas_import,
    cas_pdf,
    gmail_client,
    loan_reader,
    own_money,
    recipes,
    statement_patterns,
    triage,
    trust,
    unlock,
)
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import FinanceLoanReport, FinanceSourceRecord
from app.domains.finance.capture.unlock_contract import FormatResearcher, dump_waiting_on
from app.domains.finance.holdings import _age
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.memory.private import private_values

logger = logging.getLogger(__name__)

TELEMETRY_PURPOSE = "finance_loan_report"
PASS_LIMIT = 4
PASS_BUDGET_SECONDS = 120.0
PDF_TIMEOUT_SECONDS = 60.0
MAX_ATTEMPTS = 3
BODY_CHARS = 4_000
# An account number in a subject or filename: optionally masked, five or more digits.
_REF_HINT_RE = re.compile(r"(?<![A-Za-z0-9])(?:[0-9]*[Xx*]+[0-9Xx*]*?\d{4,}|\d{5,})(?![0-9A-Za-z])")

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- Discovery ---------------------------------------------------------------------


def _pdf_names(record: FinanceSourceRecord) -> tuple[str, ...]:
    return tuple(str(item.get("filename") or "") for item in cas_import.pdf_attachments(record))


def is_loan_report_record(record: FinanceSourceRecord) -> bool:
    """Signed by a bank or trusted lender, a PDF attached, named like a loan report,
    not a card statement."""
    if not cas_import.pdf_attachments(record):
        return False
    if not triage.looks_like_loan_report(record.dkim_domain, record.subject, _pdf_names(record)):
        return False
    return not card_statements.is_card_statement_record(record, kind="statement")


async def register(
    db: AsyncSession, user_id: str, record: FinanceSourceRecord, *, kind: str | None = None
) -> bool:
    """Queue one evidence record as a ``pending`` loan report if it is a trusted one.

    Called by the email pass's statement hook (inside its write transaction: no network
    here) and by :func:`discover`. Idempotent per record. ``kind`` is accepted for the
    hook's signature; the subject and filenames decide.
    """
    del kind
    if record.user_id != user_id or record.source != cas_import.GMAIL_SOURCE:
        return False
    if not is_loan_report_record(record):
        return False
    existing = await db.execute(
        select(FinanceLoanReport.id).where(FinanceLoanReport.source_record_id == record.id)
    )
    if existing.scalar_one_or_none() is not None:
        return False
    db.add(
        FinanceLoanReport(
            user_id=user_id,
            source_record_id=record.id,
            lender=trust.loan_signer(record.dkim_domain) or "",
            status="pending",
            received_at=record.received_at,
        )
    )
    await db.flush()
    return True


async def discover(db: AsyncSession, user_id: str) -> int:
    """Queue every loan report email not yet queued (the hook's backstop)."""
    known = select(FinanceLoanReport.source_record_id).where(FinanceLoanReport.user_id == user_id)
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == cas_import.GMAIL_SOURCE,
            FinanceSourceRecord.attachments_json.is_not(None),
            FinanceSourceRecord.dkim_domain.is_not(None),
            FinanceSourceRecord.id.not_in(known),
        )
    )
    created = 0
    for record in result.scalars().all():
        created += int(await register(db, user_id, record))
    return created


# --- Which loan ------------------------------------------------------------------------


def ref_hint(subject: str | None, names: tuple[str, ...]) -> str | None:
    """The loan account number the subject or a filename names, masked as ``XXXX<digits>``
    when the mail masks it ("4XXXXXX234760" -> "XXXX234760")."""
    for text in (subject, *names):
        found = _REF_HINT_RE.findall(text or "")
        if not found:
            continue
        token = max(found, key=lambda item: len(re.sub(r"\D", "", item)))
        masked = re.search(r"[Xx*]([0-9]+)$", token)
        return f"XXXX{masked.group(1)}" if masked else token
    return None


async def live_loans(db: AsyncSession, user_id: str, institution: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.kind == "loan",
            FinanceAccount.is_archived.is_(False),
        )
        .order_by(FinanceAccount.created_at, FinanceAccount.id)
    )
    return [row for row in result.scalars().all() if accounts.at_institution(row, institution)]


async def resolve_loan(
    db: AsyncSession, user_id: str, institution: str, last4: str | None
) -> FinanceAccount | None:
    """The owner's loan at this institution with these last four, discovered if new.

    With no digits, the owner's only live loan there, else ``None`` (unmatched).
    """
    if last4:
        return await accounts.discover_account(
            db, user_id, institution=institution, last4=last4, kind="loan"
        )
    loans = await live_loans(db, user_id, institution)
    return loans[0] if len(loans) == 1 else None


async def _locked_loan(
    db: AsyncSession, user_id: str, institution: str, hint: str | None
) -> FinanceAccount | None:
    """The loan a locked report is for, so its one question has an account.

    The subject's or filename's account digits pick it (discovered if new); with none,
    the only live loan there; with none at all, a discovered loan at the lender.
    """
    account = statement_patterns.normalise_account(hint)
    last4 = account.digits[-4:] if account is not None and len(account.digits) >= 4 else None
    if last4:
        return await resolve_loan(db, user_id, institution, last4)
    loans = await live_loans(db, user_id, institution)
    if len(loans) == 1:
        return loans[0]
    if loans:
        return None
    return await accounts.discover_account(
        db, user_id, institution=institution, last4=None, kind="loan"
    )


# --- Reading one report ------------------------------------------------------------------


@dataclass(frozen=True)
class Job:
    report_id: str
    institution: str
    message_id: str
    sender: str | None
    subject: str | None
    received_at: datetime | None
    attachments: tuple[dict, ...]
    account_id: str | None
    # In memory for this one pass; never logged (repr hidden) or stored.
    body: str = field(default="", repr=False)
    unlock: unlock.Unlock | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class ReadOutcome:
    status: str | None  # None: read; else needs_password | wrong_password | unreadable | ...
    reading: loan_reader.LoanReading | None = None
    figures: loan_reader.LoanFigures | None = None
    opened_with: str | None = None
    calls: tuple = ()


def _open(data: bytes, candidates: list[tuple[str, str]]) -> cas_pdf.PdfText:
    return cas_pdf.open_statement(data, candidates)


_RANK = {"wrong_password": 3, "needs_password": 2, "unreadable": 1}


def _locked_status(job: Job) -> str:
    """``wrong_password`` when the loan's own typed password was tried and failed."""
    own = job.unlock is not None and job.unlock.has_own_password
    return "wrong_password" if own else "needs_password"


async def _open_or_research(job: Job, data: bytes, seconds: float) -> cas_pdf.PdfText:
    """Open with every known password; when none works, research the lender's format
    once and retry the same bytes with what it found."""

    async def attempt(candidates: list[tuple[str, str]]) -> cas_pdf.PdfText:
        return await asyncio.wait_for(asyncio.to_thread(_open, data, candidates), seconds)

    try:
        return await attempt(job.unlock.candidates() if job.unlock is not None else [])
    except (cas_pdf.PdfPasswordRequired, cas_pdf.PdfWrongPassword):
        extra = await job.unlock.research() if job.unlock is not None else []
        if not extra:
            raise
        return await attempt(extra)


async def read_job(
    fetcher, token: str, job: Job, llm: LLMClient, user_id: str, *, timeout: float | None = None
) -> ReadOutcome:
    """Fetch and open ``job``'s PDFs; the first that opens is read by the model.

    Gmail and model errors propagate for the caller's attempt counter.
    """
    fallback: ReadOutcome | None = None
    for attachment in job.attachments:
        data = await asyncio.to_thread(
            fetcher,
            token,
            job.message_id,
            str(attachment["attachment_id"]),
            part_id=str(attachment.get("part_id") or ""),
        )
        try:
            pdf = await _open_or_research(
                job, data, timeout if timeout is not None else PDF_TIMEOUT_SECONDS
            )
        except (cas_pdf.PdfPasswordRequired, cas_pdf.PdfWrongPassword):
            outcome = ReadOutcome(status=_locked_status(job))
        except (cas_pdf.PdfUnreadable, TimeoutError):
            outcome = ReadOutcome(status="unreadable")
        else:
            calls: list = []
            with telemetry.llm_call_scope(TELEMETRY_PURPOSE, user_id=user_id, sink=calls.append):
                reading = await loan_reader.read_loan(
                    llm,
                    sender=job.sender,
                    subject=job.subject,
                    received_at=job.received_at,
                    body=job.body,
                    pdf_text=pdf.text,
                )
            opened_with = pdf.opened_with
            source = loan_reader.source_text(subject=job.subject, body=job.body, pdf_text=pdf.text)
            del pdf  # the text lives only for this call
            figures = loan_reader.ground(reading, source_text=source, received_at=job.received_at)
            del source
            return ReadOutcome(
                status=None,
                reading=reading,
                figures=figures,
                opened_with=opened_with,
                calls=tuple(calls),
            )
        finally:
            del data  # the bytes live only for this call
        if (
            fallback is None
            or _RANK[outcome.status or "unreadable"] > _RANK[fallback.status or "unreadable"]
        ):
            fallback = outcome
    return fallback or ReadOutcome(status="unreadable")


# --- The pass ------------------------------------------------------------------------------


def _decrypted_body(record: FinanceSourceRecord) -> str:
    if not record.raw_body_encrypted:
        return ""
    try:
        return decrypt_body(record.raw_body_encrypted)[:BODY_CHARS]
    except Exception:  # noqa: BLE001 - unreadable evidence is just "no body"
        return ""


async def _known_loan(
    db: AsyncSession, user_id: str, report: FinanceLoanReport, institution: str, hint: str | None
) -> FinanceAccount | None:
    """The loan this report is already known to be for, without creating one."""
    if report.account_id:
        return await db.get(FinanceAccount, report.account_id)
    account = statement_patterns.normalise_account(hint)
    if account is not None and len(account.digits) >= 4:
        found, _archived = await accounts.find_account(
            db, user_id, institution=institution, last4=account.digits[-4:], kind="loan"
        )
        return found
    loans = await live_loans(db, user_id, institution)
    return loans[0] if len(loans) == 1 else None


async def pending_jobs(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int,
    session: unlock.ResearchSession | None = None,
) -> list[Job]:
    rows = list(
        (
            await db.execute(
                select(FinanceLoanReport, FinanceSourceRecord)
                .join(
                    FinanceSourceRecord,
                    FinanceSourceRecord.id == FinanceLoanReport.source_record_id,
                )
                .where(
                    FinanceLoanReport.user_id == user_id,
                    FinanceLoanReport.status == "pending",
                    FinanceSourceRecord.user_id == user_id,
                )
                .order_by(FinanceLoanReport.received_at.desc(), FinanceLoanReport.id)
                .limit(limit)
            )
        ).tuples()
    )
    if not rows:
        return []
    private = await private_values(db, user_id)
    jobs: list[Job] = []
    for report, record in rows:
        institution = trust.loan_signer(record.dkim_domain) or report.lender
        hint = ref_hint(record.subject, _pdf_names(record))
        account = await _known_loan(db, user_id, report, institution, hint)
        account_id = account.id if account is not None else None
        lender = statement_patterns.lender_for_institution(institution)
        resolver = await unlock.prepare(
            db,
            session,
            kind="loan",
            issuer=institution,
            private=private,
            issuer_seed=recipes.LENDER_SEED.get(lender or "", ()),
            fallback_seed=recipes.FALLBACK_SEED,
            remembered=account.statement_pattern_id if account is not None else None,
            account_id=account_id,
            institution=institution or None,
            context=recipes.Context(loan_account=hint),
            own=unlock.own_password(private, account_id),
        )
        jobs.append(
            Job(
                report_id=report.id,
                institution=institution,
                message_id=record.external_message_id,
                sender=record.sender,
                subject=record.subject,
                received_at=record.received_at,
                attachments=cas_import.pdf_attachments(record),
                account_id=account_id,
                body=_decrypted_body(record),
                unlock=resolver,
            )
        )
    return jobs


_NOTES = {
    # pragma: allowlist nextline secret
    "needs_password": "Encrypted: no known password format opens it yet.",
    "wrong_password": "The saved statement password does not open it.",  # pragma: allowlist secret
    "unreadable": "The loan report PDF could not be read.",
    "not_report": "The attachment is not a loan report.",
    "superseded": "A newer report for this loan was already read.",
}


async def _pending(db: AsyncSession, user_id: str, report_id: str) -> FinanceLoanReport | None:
    report = await db.get(FinanceLoanReport, report_id)
    if report is None or report.user_id != user_id or report.status != "pending":
        return None
    return report


def _finish(report: FinanceLoanReport, status: str, note: str | None) -> str:
    report.status = status
    report.note = note[:255] if note else None
    report.processed_at = _utcnow()
    return status


async def superseded_before_read(db: AsyncSession, user_id: str, job: Job) -> bool:
    """A later ``ok`` report from the same lender already owns the loan: no read needed.

    When the mail names the loan's digits, only a later report for those digits counts,
    so two loans at one lender never supersede each other.
    """
    report = await _pending(db, user_id, job.report_id)
    if report is None or report.received_at is None:
        return False
    later = (
        (
            await db.execute(
                select(FinanceLoanReport).where(
                    FinanceLoanReport.user_id == user_id,
                    FinanceLoanReport.lender == report.lender,
                    FinanceLoanReport.status == "ok",
                    FinanceLoanReport.received_at > report.received_at,
                )
            )
        )
        .scalars()
        .all()
    )
    hint = statement_patterns.normalise_account(ref_hint(job.subject, _pdf_names_of(job)))
    tail = hint.digits[-4:] if hint is not None and len(hint.digits) >= 4 else None
    if tail is None and later and await _live_loans_at(db, user_id, job.institution) != 1:
        return False  # the mail names no loan and the lender has several: read it
    for other in later:
        other_digits = re.sub(r"\D", "", other.account_ref or "")
        if tail is None or not other_digits or other_digits.endswith(tail):
            _finish(report, "superseded", _NOTES["superseded"])
            await db.flush()
            return True
    return False


async def _live_loans_at(db: AsyncSession, user_id: str, institution: str | None) -> int:
    result = await db.execute(
        select(FinanceAccount.id).where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.kind == "loan",
            FinanceAccount.institution == institution,
            FinanceAccount.is_archived.is_(False),
        )
    )
    return len(result.all())


def _pdf_names_of(job: Job) -> tuple[str, ...]:
    return tuple(str(item.get("filename") or "") for item in job.attachments)


async def _note_failure(db: AsyncSession, user_id: str, report_id: str, error: str) -> None:
    report = await _pending(db, user_id, report_id)
    if report is None:
        return
    report.attempts = (report.attempts or 0) + 1
    if report.attempts >= MAX_ATTEMPTS:
        _finish(report, "failed", f"The report could not be fetched or read ({error}).")
    await db.flush()


def _store(report: FinanceLoanReport, figures: loan_reader.LoanFigures) -> None:
    report.lender_name = figures.lender_name
    report.loan_kind = figures.loan_kind
    report.account_ref = figures.account_ref
    report.as_of = figures.as_of
    report.sanction_minor = figures.sanction_minor
    report.outstanding_minor = figures.outstanding_minor
    report.outstanding_interest_minor = figures.outstanding_interest_minor
    report.outstanding_charges_minor = figures.outstanding_charges_minor
    report.drawing_power_minor = figures.drawing_power_minor
    report.available_for_disbursement_minor = figures.available_to_draw_minor
    report.shortfall_minor = figures.shortfall_minor
    report.dp_to_loan_percent = figures.coverage_percent
    report.pledged_value_minor = figures.collateral_value_minor
    report.emi_minor = figures.emi_minor
    report.next_due_on = figures.next_due_on
    report.interest_rate_percent = figures.interest_rate_percent
    report.facts_json = figures.facts_json()


async def _rivals(
    db: AsyncSession, user_id: str, report: FinanceLoanReport
) -> list[FinanceLoanReport]:
    """The other ``ok`` reports for the same loan (by account, else lender + reference)."""
    query = select(FinanceLoanReport).where(
        FinanceLoanReport.user_id == user_id,
        FinanceLoanReport.status == "ok",
        FinanceLoanReport.id != report.id,
    )
    if report.account_id:
        query = query.where(FinanceLoanReport.account_id == report.account_id)
    else:
        query = query.where(
            FinanceLoanReport.account_id.is_(None),
            FinanceLoanReport.lender == report.lender,
            FinanceLoanReport.account_ref == report.account_ref
            if report.account_ref
            else FinanceLoanReport.account_ref.is_(None),
        )
    return list((await db.execute(query)).scalars().all())


async def _apply(db: AsyncSession, user_id: str, job: Job, outcome: ReadOutcome) -> str:
    report = await _pending(db, user_id, job.report_id)
    if report is None:
        return "skipped"
    for call in outcome.calls:
        db.add(LLMCall(**asdict(call)))
    if job.unlock is not None:
        # Research results are kept even when the report stays locked (once a week).
        await job.unlock.record(db, None)
    report.waiting_on = None

    if outcome.status in ("needs_password", "wrong_password"):
        account = await db.get(FinanceAccount, job.account_id) if job.account_id else None
        if account is None:
            account = await _locked_loan(
                db, user_id, job.institution, ref_hint(job.subject, _pdf_names_of(job))
            )
        report.account_id = account.id if account is not None else None
        status = _finish(report, outcome.status, _NOTES[outcome.status])
        if job.unlock is not None:
            report.waiting_on = dump_waiting_on(job.unlock.waiting_on(account_id=report.account_id))
    elif outcome.status is not None:
        status = _finish(report, outcome.status, _NOTES.get(outcome.status))
    elif outcome.reading is None or not outcome.reading.is_loan_report:
        status = _finish(report, "not_report", _NOTES["not_report"])
    elif outcome.figures is None:
        status = _finish(report, "unreadable", "no outstanding stated")
    else:
        status = await _apply_figures(db, user_id, report, job, outcome)
    await db.flush()
    write_effect(EffectResource.finance)
    return status


def balance_after_payments(
    outstanding_minor: int, as_of: date, payments: list[tuple[date, int]]
) -> int:
    """The report's outstanding minus the payments it could not include (pure).

    A payment dated on or before ``as_of`` is already in the report
    (``own_money.outstanding_after``); a later one lowers it; never below 0.
    """
    balance = outstanding_minor
    as_of_at = datetime.combine(as_of, dt_time())
    for paid_on, amount in payments:
        balance = own_money.outstanding_after(balance, as_of_at, paid_on, amount)
    return balance


async def _paid_after(
    db: AsyncSession, user_id: str, loan_id: str, as_of: date
) -> list[tuple[date, int]]:
    """Posted, undeleted transfers into this loan dated after ``as_of``."""
    rows = await db.execute(
        select(FinanceTransaction.occurred_on, FinanceTransaction.amount_minor).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.counter_account_id == loan_id,
            FinanceTransaction.direction == "transfer",
            FinanceTransaction.status == "posted",
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.occurred_on > as_of,
        )
    )
    return [(day, amount) for day, amount in rows.all()]


async def _apply_figures(
    db: AsyncSession, user_id: str, report: FinanceLoanReport, job: Job, outcome: ReadOutcome
) -> str:
    figures = outcome.figures
    assert figures is not None  # noqa: S101 - the caller checked
    account: FinanceAccount | None = None
    if figures.last4 is None and job.account_id:
        account = await db.get(FinanceAccount, job.account_id)
    if account is None:
        account = await resolve_loan(db, user_id, job.institution, figures.last4)
    if account is not None and account.discovered:
        # The lender's own report proves the loan is the owner's, unless the digits
        # are another kind's or bank's (the owner is asked then).
        await accounts.confirm_owned(db, user_id, account)
    if job.unlock is not None:
        await job.unlock.record(db, outcome.opened_with, account)

    report.lender = job.institution
    report.account_id = account.id if account is not None else None
    _store(report, figures)
    rivals = await _rivals(db, user_id, report)
    mine = _age(report.as_of, report.received_at)
    if any(_age(other.as_of, other.received_at) > mine for other in rivals):
        return _finish(report, "superseded", _NOTES["superseded"])
    for other in rivals:
        _finish(other, "superseded", _NOTES["superseded"])
    status = _finish(report, "ok", None)
    if account is not None and not account.is_archived:
        paid_after = await _paid_after(db, user_id, account.id, figures.as_of)
        await finance_service.update_account(
            db,
            user_id,
            account,
            {
                "balance_minor": balance_after_payments(
                    figures.outstanding_minor, figures.as_of, paid_after
                ),
                "balance_as_of": datetime.combine(figures.as_of, dt_time()),
            },
            owner_edit=False,
        )
    return status


@dataclass
class LoanPassReport:
    status: str = "done"  # done | busy | no_connection | reauth_required | budget
    discovered: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def count(self, status: str) -> None:
        self.by_status[status] = self.by_status.get(status, 0) + 1


async def process_statements(
    db: AsyncSession,
    user_id: str,
    *,
    llm: LLMClient | None = None,
    fetcher=gmail_client.fetch_attachment,
    limit: int = PASS_LIMIT,
    budget_seconds: float = PASS_BUDGET_SECONDS,
    researcher: FormatResearcher | None | object = unlock.DEFAULT,
) -> LoanPassReport:
    """One bounded loan-report pass for one owner (at most ``limit`` model reads).

    ``researcher`` looks up an unknown lender's password format (``None``: no
    research; the default is the production researcher when one is configured).
    """
    if user_id in _in_flight:
        return LoanPassReport(status="busy")
    _in_flight.add(user_id)
    try:
        session = unlock.ResearchSession(unlock.resolve_researcher(researcher))
        return await _process(
            db,
            user_id,
            llm=llm,
            fetcher=fetcher,
            limit=limit,
            budget=budget_seconds,
            session=session,
        )
    finally:
        _in_flight.discard(user_id)


async def _process(
    db: AsyncSession,
    user_id: str,
    *,
    llm: LLMClient | None,
    fetcher,
    limit: int,
    budget: float,
    session: unlock.ResearchSession | None = None,
) -> LoanPassReport:
    report = LoanPassReport()
    report.discovered = await discover(db, user_id)
    # Superseded rows cost no read, so look past them for up to ``limit`` reads.
    jobs = await pending_jobs(db, user_id, limit=limit * 4, session=session)
    token = await cas_import.gmail_token(db, user_id) if jobs else None
    # End the read transaction: the network and model calls must not hold the writer.
    await db.commit()
    if jobs and token is None:
        report.status = "no_connection"
        return report

    started = time.monotonic()
    reads = 0
    for job in jobs:
        if await superseded_before_read(db, user_id, job):
            await db.commit()
            report.count("superseded")
            continue
        await db.commit()
        if reads >= limit:
            break
        if reads and time.monotonic() - started > budget:
            report.status = "budget"
            break
        reads += 1
        try:
            llm = llm or get_llm_client(settings.extraction_model)
            outcome = await read_job(fetcher, token, job, llm, user_id)
        except gmail_client.GmailReauthRequired:
            report.status = "reauth_required"
            break
        except Exception as exc:  # noqa: BLE001 - one report costs one attempt
            logger.warning(
                "finance loan report read failed user=%s report=%s error=%s",
                user_id,
                job.report_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, job.report_id, type(exc).__name__)
            await db.commit()
            report.count("retry")
            continue
        try:
            status = await _apply(db, user_id, job, outcome)
            await unlock.sync_bell(db, user_id)
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            logger.warning(
                "finance loan report import failed user=%s report=%s error=%s",
                user_id,
                job.report_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, job.report_id, type(exc).__name__)
            await db.commit()
            report.count("retry")
            continue
        report.count(status)
    logger.info(
        "finance loan reports user=%s discovered=%d outcomes=%s",
        user_id,
        report.discovered,
        report.by_status,
    )
    return report


async def run_user_import(user_id: str) -> None:
    """Background target after a password or identity save; never raises."""
    from app.core.db import async_session

    try:
        async with async_session() as db:
            await process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance loan reports import failed user=%s", user_id)


__all__ = [
    "Job",
    "LoanPassReport",
    "ReadOutcome",
    "discover",
    "is_loan_report_record",
    "process_statements",
    "read_job",
    "register",
    "resolve_loan",
    "run_user_import",
]
