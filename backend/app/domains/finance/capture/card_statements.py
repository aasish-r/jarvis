"""Card statement emails -> facts on the card account (#528).

Follows the CAS pass (``cas_import``, ADR-0055 Addendum #6) step for step:

1. **Queue.** Gmail evidence signed by HDFC or ICICI (DKIM, ``trust``), carrying a PDF
   and reading as a card statement, gets one ``finance_card_statements`` row
   (``pending``) from the email pass's statement hook or from :func:`discover`. One
   row per evidence record: idempotent.
2. **Read, then commit.** Pending rows, each card's remembered pattern id, its own
   password and the Statement identity are read, and the candidate passwords
   derived in memory, before any network call; the transaction commits first.
3. **Fetch** each PDF (``gmail_client.fetch_attachment``, in a thread), **open and parse**
   it in a thread under a timeout (``cas_pdf`` + ``card_parsers``). The bytes and the
   text are discarded; only the facts are written.
4. **Write** one statement's outcome and commit.

**Passwords.** For each statement the candidates are: the pattern id remembered for
that card, the card's own stored password, then every other pattern for the issuer
(``statement_patterns``), all derived from the encrypted Statement identity in
memory. The id of the pattern that worked is stored on the card account; the derived
password never is. When nothing opens the PDF the statement waits as
``needs_password`` / ``wrong_password``: that is the one quiet Money question for
that card (:func:`questions`), and it stays quiet. A statement is retried only when
the owner saves that card's password or the identity; there is no retry loop.

**Facts, not ledger rows.** A statement never books or changes an Expense. Its fee
and cashback lines are kept as facts and matched, at read time, to the rows alerts
already captured (including #527's cashback-flagged refunds) so nothing counts
twice (:func:`card_facts`). A fee suggests the card's yearly fee Bill
(:func:`fee_suggestions`, surfaced through ``service.suggested_bills``). Reward points
are a balance only.

Nothing here logs a body, a figure, an identity field or a password.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture import (
    accounts,
    card_parsers,
    cas_import,
    cas_pdf,
    gmail_client,
    statement_identity,
    statement_patterns,
    trust,
)
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceBill, FinanceTransaction

logger = logging.getLogger(__name__)

PASS_LIMIT = 4
PASS_BUDGET_SECONDS = 90.0
PDF_TIMEOUT_SECONDS = 60.0
MAX_ATTEMPTS = 3
CARD_PASSWORD_LABEL = "card_password"  # noqa: S105  # pragma: allowlist secret
MATCH_DAYS = 5
_CARD_RE = re.compile(r"\bcard\b|\bcredit\s*card\b", re.IGNORECASE)
_STATEMENT_RE = re.compile(r"\bstatement\b|\be-?stmt\b|\bbill\b", re.IGNORECASE)
_VISIBLE_QUESTIONS = ("needs_password", "wrong_password")

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- Discovery ----------------------------------------------------------------


def issuer_of(record: FinanceSourceRecord) -> str | None:
    return statement_patterns.issuer_for_institution(
        trust.institution_for_domain(record.dkim_domain)
    )


def looks_like_card_statement(
    kind: str | None, subject: str | None, filenames: tuple[str, ...]
) -> bool:
    """A card statement, not a savings-account one: the subject or a filename says card."""
    named = " ".join([subject or "", *filenames])
    if not _CARD_RE.search(named):
        return False
    return kind == "statement" or bool(_STATEMENT_RE.search(named))


def is_card_statement_record(record: FinanceSourceRecord, *, kind: str | None = None) -> bool:
    attachments = cas_import.pdf_attachments(record)
    if not attachments or issuer_of(record) is None:
        return False
    names = tuple(str(item.get("filename") or "") for item in attachments)
    return looks_like_card_statement(kind or record.kind, record.subject, names)


async def register(
    db: AsyncSession, user_id: str, record: FinanceSourceRecord, *, kind: str | None = None
) -> bool:
    """Queue one evidence record as a ``pending`` card statement if it is a trusted one.

    Called by the email pass's statement hook (inside its write transaction: no network
    here) and by :func:`discover`. Idempotent per record.
    """
    if record.user_id != user_id or record.source != cas_import.GMAIL_SOURCE:
        return False
    if not is_card_statement_record(record, kind=kind):
        return False
    existing = await db.execute(
        select(FinanceCardStatement.id).where(FinanceCardStatement.source_record_id == record.id)
    )
    if existing.scalar_one_or_none() is not None:
        return False
    db.add(
        FinanceCardStatement(
            user_id=user_id,
            source_record_id=record.id,
            issuer=issuer_of(record),
            status="pending",
            received_at=record.received_at,
        )
    )
    await db.flush()
    return True


async def discover(db: AsyncSession, user_id: str) -> int:
    """Queue every card statement email not yet queued (the hook's backstop)."""
    known = select(FinanceCardStatement.source_record_id).where(
        FinanceCardStatement.user_id == user_id
    )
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


# --- Which card -----------------------------------------------------------------


def _hint(record: FinanceSourceRecord) -> str | None:
    """The card's last four from the email's subject, filenames or body (in memory)."""
    names = [str(item.get("filename") or "") for item in cas_import.pdf_attachments(record)]
    body = ""
    if record.raw_body_encrypted:
        try:
            body = decrypt_body(record.raw_body_encrypted)[:4000]
        except Exception:  # noqa: BLE001 - unreadable evidence is just "no hint"
            body = ""
    return card_parsers.card_last4(record.subject, *names, body)


async def _live_cards(db: AsyncSession, user_id: str, institution: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.kind == "credit_card",
            FinanceAccount.is_archived.is_(False),
        )
        .order_by(FinanceAccount.created_at, FinanceAccount.id)
    )
    return [row for row in result.scalars().all() if accounts.at_institution(row, institution)]


async def resolve_card(
    db: AsyncSession, user_id: str, institution: str, last4: str | None
) -> FinanceAccount | None:
    """The owner's card for this institution and last four, discovered if new.

    With no digits, the owner's only live card at that issuer; with several, ``None``
    (the statement then says it cannot tell which card it is for). ``None`` too when
    the owner archived that card.
    """
    if last4:
        return await accounts.discover_account(
            db, user_id, institution=institution, last4=last4, kind="credit_card"
        )
    cards = await _live_cards(db, user_id, institution)
    return cards[0] if len(cards) == 1 else None


# --- Reading one statement --------------------------------------------------------


@dataclass(frozen=True)
class Job:
    statement_id: str
    issuer: str
    institution: str
    message_id: str
    received_at: datetime | None
    attachments: tuple[dict, ...]
    account_id: str | None
    # Derived in memory for this one pass; never logged (repr hidden) or stored.
    candidates: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    had_card_password: bool = False


@dataclass(frozen=True)
class ReadOutcome:
    parsed: card_parsers.ParsedCardStatement | None
    status: str | None
    opened_with: str | None = None


def build_candidates(
    issuer: str,
    identity: statement_patterns.Identity | None,
    account: FinanceAccount | None,
    user_id: str,
) -> tuple[tuple[tuple[str, str], ...], bool]:
    """The ordered ``(label, password)`` to try for one statement, and whether the card
    has its own stored password. Remembered pattern first, then the card's own password,
    then every other pattern for the issuer."""
    own = statement_identity.card_password(account, user_id) if account is not None else None
    derived: list[tuple[str, str]] = []
    if identity is not None:
        last4s = (account.last4,) if account is not None and account.last4 else identity.card_last4s
        remembered = account.statement_pattern_id if account is not None else None
        derived = statement_patterns.candidates(
            issuer, identity, last4s=tuple(last4s), remembered=remembered
        )
    ordered = list(derived)
    if own:
        at = (
            1
            if derived and account is not None and derived[0][0] == account.statement_pattern_id
            else 0
        )
        ordered.insert(at, (CARD_PASSWORD_LABEL, own))
    return tuple(ordered), bool(own)


def _open_and_parse(issuer: str, data: bytes, candidates: list[tuple[str, str]]):
    pdf = cas_pdf.open_statement(data, candidates)
    return pdf, card_parsers.parse_card_statement(issuer, pdf.text)


async def read_statement(
    fetcher, token: str, job: Job, *, timeout: float | None = None
) -> ReadOutcome:
    """Fetch, open and parse ``job``'s PDFs; the first that reads as a card statement wins.

    Gmail errors propagate for the caller's attempt counter.
    """
    fallback: ReadOutcome | None = None
    rank = {"wrong_password": 3, "needs_password": 2, "not_statement": 1, "unreadable": 0}
    for attachment in job.attachments:
        data = await asyncio.to_thread(
            fetcher,
            token,
            job.message_id,
            str(attachment["attachment_id"]),
            part_id=str(attachment.get("part_id") or ""),
        )
        try:
            pdf, parsed = await asyncio.wait_for(
                asyncio.to_thread(_open_and_parse, job.issuer, data, list(job.candidates)),
                timeout if timeout is not None else PDF_TIMEOUT_SECONDS,
            )
        except cas_pdf.PdfPasswordRequired:
            outcome = ReadOutcome(parsed=None, status="needs_password")
        except cas_pdf.PdfWrongPassword:
            status = "wrong_password" if job.had_card_password else "needs_password"
            outcome = ReadOutcome(parsed=None, status=status)
        except (cas_pdf.PdfUnreadable, TimeoutError):
            outcome = ReadOutcome(parsed=None, status="unreadable")
        else:
            outcome = ReadOutcome(
                parsed=parsed,
                status=None if parsed.is_statement else "not_statement",
                opened_with=pdf.opened_with,
            )
            if parsed.is_statement:
                return outcome
        finally:
            del data  # the bytes live only for this call
        if (
            fallback is None
            or rank[outcome.status or "unreadable"] > rank[fallback.status or "unreadable"]
        ):
            fallback = outcome
    return fallback or ReadOutcome(parsed=None, status="unreadable")


# --- The pass ----------------------------------------------------------------------


async def pending_jobs(db: AsyncSession, user_id: str, *, limit: int) -> list[Job]:
    rows = (
        await db.execute(
            select(FinanceCardStatement, FinanceSourceRecord)
            .join(
                FinanceSourceRecord,
                FinanceSourceRecord.id == FinanceCardStatement.source_record_id,
            )
            .where(
                FinanceCardStatement.user_id == user_id,
                FinanceCardStatement.status == "pending",
                FinanceSourceRecord.user_id == user_id,
            )
            .order_by(FinanceCardStatement.received_at.desc())
            .limit(limit)
        )
    ).tuples()
    rows = list(rows)
    if not rows:
        return []
    identity = await statement_identity.load_identity(db, user_id)
    jobs: list[Job] = []
    for statement, record in rows:
        institution = trust.institution_for_domain(record.dkim_domain) or ""
        account = None
        if statement.account_id:
            account = await db.get(FinanceAccount, statement.account_id)
        if account is None:
            account = await resolve_card(db, user_id, institution, _hint(record))
            if account is not None:
                statement.account_id = account.id
        # With no card known yet, card-bound patterns try each last-4 the owner listed.
        candidates, had_own = build_candidates(statement.issuer, identity, account, user_id)
        jobs.append(
            Job(
                statement_id=statement.id,
                issuer=statement.issuer,
                institution=institution,
                message_id=record.external_message_id,
                received_at=record.received_at,
                attachments=cas_import.pdf_attachments(record),
                account_id=account.id if account is not None else None,
                candidates=candidates,
                had_card_password=had_own,
            )
        )
    await db.flush()
    return jobs


_NOTES = {
    # pragma: allowlist nextline secret
    "needs_password": "Encrypted: add this card's password in Money settings.",
    "wrong_password": "The saved statement password does not open it.",  # pragma: allowlist secret
    "unreadable": "The statement PDF could not be read.",
    "not_statement": "The attachment is not a credit-card statement.",
}


async def _finish(
    db: AsyncSession, user_id: str, statement_id: str, status: str, note: str
) -> FinanceCardStatement | None:
    statement = await db.get(FinanceCardStatement, statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return None
    statement.status = status
    statement.note = note[:255]
    statement.processed_at = _utcnow()
    await db.flush()
    write_effect(EffectResource.finance)
    return statement


async def _note_failure(db: AsyncSession, user_id: str, statement_id: str, error: str) -> None:
    statement = await db.get(FinanceCardStatement, statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return
    statement.attempts = (statement.attempts or 0) + 1
    if statement.attempts >= MAX_ATTEMPTS:
        statement.status = "failed"
        statement.note = f"Gmail would not return the statement ({error})."[:255]
        statement.processed_at = _utcnow()
    await db.flush()


async def _sync_bell(db: AsyncSession, user_id: str) -> None:
    """Mirror the locked cards into the bell (#537); a bell failure never costs the import."""
    from app.domains.finance import statement_bell  # lazy: it builds on this module

    try:
        async with db.begin_nested():
            await statement_bell.sync_statement_password_bell(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance statement bell sync failed user=%s", user_id)


async def _apply(db: AsyncSession, user_id: str, job: Job, outcome: ReadOutcome) -> str:
    statement = await db.get(FinanceCardStatement, job.statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return "skipped"
    parsed = outcome.parsed
    if parsed is None or not parsed.is_statement:
        status = outcome.status or "unreadable"
        await _finish(db, user_id, job.statement_id, status, _NOTES[status])
        return status

    account = await db.get(FinanceAccount, statement.account_id) if statement.account_id else None
    if account is None:
        account = await resolve_card(db, user_id, job.institution, parsed.card_last4)
    if account is None:
        await _finish(
            db,
            user_id,
            job.statement_id,
            "unreadable",
            "Could not tell which card this statement is for. "
            "List the card's last 4 digits in Statement identity.",
        )
        return "unreadable"
    statement.account_id = account.id

    if outcome.opened_with in statement_patterns.known_pattern_ids():
        account.statement_pattern_id = outcome.opened_with

    twin = (
        await db.execute(
            select(FinanceCardStatement.id).where(
                FinanceCardStatement.account_id == account.id,
                FinanceCardStatement.period_end == parsed.period_end,
                FinanceCardStatement.status == "ok",
                FinanceCardStatement.id != statement.id,
            )
        )
    ).first()
    statement.period_start = parsed.period_start
    statement.period_end = parsed.period_end
    statement.processed_at = _utcnow()
    if twin is not None:
        statement.status = "duplicate"
        statement.note = "This cycle's statement was already read."
        await db.flush()
        return "duplicate"
    statement.status = "ok"
    statement.due_on = parsed.due_on
    statement.total_due_minor = parsed.total_due_minor
    statement.min_due_minor = parsed.min_due_minor
    statement.annual_fee_minor = parsed.total("annual_fee")
    statement.late_fee_minor = parsed.total("late_fee")
    statement.gst_minor = parsed.total("gst")
    statement.cashback_minor = parsed.total("cashback")
    statement.reward_points = parsed.reward_points
    statement.lines_json = [line.as_json() for line in parsed.lines]
    statement.note = None
    await db.flush()
    write_effect(EffectResource.finance)
    return "ok"


@dataclass
class CardReport:
    status: str = "done"  # done | busy | no_connection | reauth_required | budget
    discovered: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def count(self, status: str) -> None:
        self.by_status[status] = self.by_status.get(status, 0) + 1


async def process_statements(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=gmail_client.fetch_attachment,
    limit: int = PASS_LIMIT,
    budget_seconds: float = PASS_BUDGET_SECONDS,
) -> CardReport:
    """One bounded card-statement pass for one owner."""
    if user_id in _in_flight:
        return CardReport(status="busy")
    _in_flight.add(user_id)
    try:
        return await _process(db, user_id, fetcher=fetcher, limit=limit, budget=budget_seconds)
    finally:
        _in_flight.discard(user_id)


async def _process(
    db: AsyncSession, user_id: str, *, fetcher, limit: int, budget: float
) -> CardReport:
    report = CardReport()
    report.discovered = await discover(db, user_id)
    jobs = await pending_jobs(db, user_id, limit=limit)
    token = await cas_import.gmail_token(db, user_id) if jobs else None
    # End the read transaction: the network call must not hold the SQLite writer.
    await db.commit()
    if jobs and token is None:
        report.status = "no_connection"
        return report

    started = time.monotonic()
    for index, job in enumerate(jobs):
        if index and time.monotonic() - started > budget:
            report.status = "budget"
            break
        try:
            outcome = await read_statement(fetcher, token, job)
        except gmail_client.GmailReauthRequired:
            report.status = "reauth_required"
            break
        except Exception as exc:  # noqa: BLE001 - one statement costs one attempt
            logger.warning(
                "finance card statement fetch failed user=%s statement=%s error=%s",
                user_id,
                job.statement_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, job.statement_id, type(exc).__name__)
            await db.commit()
            report.count("retry")
            continue
        try:
            status = await _apply(db, user_id, job, outcome)
            await _sync_bell(db, user_id)
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            logger.warning(
                "finance card statement import failed user=%s statement=%s error=%s",
                user_id,
                job.statement_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, job.statement_id, type(exc).__name__)
            await db.commit()
            report.count("retry")
            continue
        report.count(status)
    logger.info(
        "finance card statements user=%s discovered=%d outcomes=%s",
        user_id,
        report.discovered,
        report.by_status,
    )
    return report


async def run_user_import(user_id: str) -> None:
    """Background target after a password or identity save; never raises.

    The same save re-queues locked loan reports (#541), so their pass runs too.
    """
    from app.core.db import async_session
    from app.domains.finance.capture import loan_report  # lazy: it builds on this module

    try:
        async with async_session() as db:
            await process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance card statements import failed user=%s", user_id)
    await loan_report.run_user_import(user_id)


# --- Reads ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Question:
    """One quiet Money question: this card's statements (or this loan's reports) are locked."""

    account_id: str
    account_name: str
    issuer: str  # the card issuer, or the loan's lender (#541)
    status: str  # needs_password | wrong_password
    statement_date: date | None
    kind: str = "credit_card"  # credit_card | loan


async def questions(db: AsyncSession, user_id: str) -> list[Question]:
    """One per card whose newest statement, or loan whose newest report (#541), could
    not be opened. No password, no value."""
    return [*await _card_questions(db, user_id), *await _loan_questions(db, user_id)]


async def _loan_questions(db: AsyncSession, user_id: str) -> list[Question]:
    result = await db.execute(
        select(FinanceLoanReport, FinanceAccount)
        .join(FinanceAccount, FinanceAccount.id == FinanceLoanReport.account_id)
        .where(
            FinanceLoanReport.user_id == user_id,
            FinanceLoanReport.status.in_(_VISIBLE_QUESTIONS),
            FinanceAccount.kind == "loan",
            FinanceAccount.is_archived.is_(False),
        )
        .order_by(FinanceLoanReport.received_at.desc(), FinanceLoanReport.created_at.desc())
    )
    seen: dict[str, Question] = {}
    for report, account in result.tuples():
        seen.setdefault(
            account.id,
            Question(
                account_id=account.id,
                account_name=account.name,
                issuer=report.lender,
                status=report.status,
                statement_date=report.received_at.date() if report.received_at else None,
                kind="loan",
            ),
        )
    return list(seen.values())


async def _card_questions(db: AsyncSession, user_id: str) -> list[Question]:
    result = await db.execute(
        select(FinanceCardStatement, FinanceAccount)
        .join(FinanceAccount, FinanceAccount.id == FinanceCardStatement.account_id)
        .where(
            FinanceCardStatement.user_id == user_id,
            FinanceCardStatement.status.in_(_VISIBLE_QUESTIONS),
            FinanceAccount.is_archived.is_(False),
        )
        .order_by(FinanceCardStatement.received_at.desc(), FinanceCardStatement.created_at.desc())
    )
    seen: dict[str, Question] = {}
    for statement, account in result.tuples():
        seen.setdefault(
            account.id,
            Question(
                account_id=account.id,
                account_name=account.name,
                issuer=statement.issuer,
                status=statement.status,
                statement_date=statement.received_at.date() if statement.received_at else None,
            ),
        )
    return list(seen.values())


@dataclass(frozen=True)
class FactLine:
    kind: str  # annual_fee | late_fee | gst | cashback
    on: date | None
    amount_minor: int
    captured_transaction_id: str | None  # the alert-captured row this line is, if any


@dataclass(frozen=True)
class CardFacts:
    """One card cycle's statement facts, with the alert-captured rows already matched."""

    account_id: str
    period_start: date | None
    period_end: date | None
    due_on: date | None
    total_due_minor: int | None
    min_due_minor: int | None
    annual_fee_minor: int
    late_fee_minor: int
    gst_minor: int
    cashback_minor: int
    reward_points: int | None
    lines: tuple[FactLine, ...]

    @property
    def cashback_captured_minor(self) -> int:
        """Cashback the statement states that an alert already booked (flagged rows, #527)."""
        return sum(
            line.amount_minor
            for line in self.lines
            if line.kind == "cashback" and line.captured_transaction_id
        )

    @property
    def cashback_statement_only_minor(self) -> int:
        """Cashback only the statement knows: add this to the captured rows, not the total."""
        return self.cashback_minor - self.cashback_captured_minor

    def fee_lines(self) -> tuple[FactLine, ...]:
        return tuple(line for line in self.lines if line.kind != "cashback")

    @property
    def fees_statement_only_minor(self) -> int:
        """Fee lines (annual, late, GST) no alert captured."""
        return sum(
            line.amount_minor for line in self.fee_lines() if not line.captured_transaction_id
        )


def _line_from_json(item: dict) -> tuple[str, date | None, int] | None:
    try:
        on = date.fromisoformat(item["on"]) if item.get("on") else None
        return str(item["kind"]), on, int(item["amount_minor"])
    except (KeyError, TypeError, ValueError):
        return None


async def _match_lines(
    db: AsyncSession, user_id: str, statement: FinanceCardStatement
) -> tuple[FactLine, ...]:
    """Each stored line, tagged with the captured row it duplicates (each row once)."""
    stored = [parsed for item in statement.lines_json or [] if (parsed := _line_from_json(item))]
    if not stored or statement.account_id is None:
        return tuple(FactLine(kind, on, amount, None) for kind, on, amount in stored)
    window_start = (statement.period_start or statement.period_end or date.min) - timedelta(
        days=MATCH_DAYS
    )
    window_end = (statement.period_end or date.max) + timedelta(days=MATCH_DAYS)
    rows = (
        (
            await db.execute(
                select(FinanceTransaction).where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.account_id == statement.account_id,
                    FinanceTransaction.deleted_at.is_(None),
                    FinanceTransaction.status == "posted",
                    FinanceTransaction.occurred_on >= window_start,
                    FinanceTransaction.occurred_on <= window_end,
                )
            )
        )
        .scalars()
        .all()
    )
    used: set[str] = set()
    out: list[FactLine] = []
    for kind, on, amount in stored:
        wanted_direction = "refund" if kind == "cashback" else "expense"
        match = None
        for row in sorted(rows, key=lambda r: abs((r.occurred_on - on).days) if on else 0):
            if row.id in used or row.amount_minor != amount or row.direction != wanted_direction:
                continue
            if (kind == "cashback") != bool(row.cashback):
                continue
            if on is not None and abs((row.occurred_on - on).days) > MATCH_DAYS:
                continue
            match = row
            break
        if match is not None:
            used.add(match.id)
        out.append(FactLine(kind, on, amount, match.id if match is not None else None))
    return tuple(out)


async def card_facts(
    db: AsyncSession, user_id: str, account_id: str, *, period_end: date | None = None
) -> list[CardFacts]:
    """The card's read cycles, newest first (or just the one ending ``period_end``).

    This is the read #520's value ledger uses: ``cashback_statement_only_minor`` plus
    the cashback-flagged rows is the card's cashback earned for the cycle, and
    ``fee_lines`` are the fees charged (``captured_transaction_id`` set when an alert
    already booked that exact charge).
    """
    query = select(FinanceCardStatement).where(
        FinanceCardStatement.user_id == user_id,
        FinanceCardStatement.account_id == account_id,
        FinanceCardStatement.status == "ok",
    )
    if period_end is not None:
        query = query.where(FinanceCardStatement.period_end == period_end)
    rows = (
        (await db.execute(query.order_by(FinanceCardStatement.period_end.desc()))).scalars().all()
    )
    facts: list[CardFacts] = []
    for row in rows:
        facts.append(
            CardFacts(
                account_id=account_id,
                period_start=row.period_start,
                period_end=row.period_end,
                due_on=row.due_on,
                total_due_minor=row.total_due_minor,
                min_due_minor=row.min_due_minor,
                annual_fee_minor=row.annual_fee_minor,
                late_fee_minor=row.late_fee_minor,
                gst_minor=row.gst_minor,
                cashback_minor=row.cashback_minor,
                reward_points=row.reward_points,
                lines=await _match_lines(db, user_id, row),
            )
        )
    return facts


@dataclass(frozen=True)
class FeeSuggestion:
    account_id: str
    account_name: str
    institution: str | None
    amount_minor: int
    charged_on: date


async def fee_suggestions(db: AsyncSession, user_id: str) -> list[FeeSuggestion]:
    """Cards whose statement charged an annual or renewal fee and that no yearly Bill tracks.

    A card is tracked by any yearly Bill whose ``account_id`` is that card, paused ones
    included. The newest fee wins. A "Not a bill" dismissal is applied by the caller,
    ``service.suggested_bills``, not here.
    """
    tracked = set(
        (
            await db.execute(
                select(FinanceBill.account_id).where(
                    FinanceBill.user_id == user_id,
                    FinanceBill.recurrence == "yearly",
                    FinanceBill.account_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    rows = (
        await db.execute(
            select(FinanceCardStatement, FinanceAccount)
            .join(FinanceAccount, FinanceAccount.id == FinanceCardStatement.account_id)
            .where(
                FinanceCardStatement.user_id == user_id,
                FinanceCardStatement.status == "ok",
                FinanceCardStatement.annual_fee_minor > 0,
                FinanceAccount.is_archived.is_(False),
            )
            .order_by(FinanceCardStatement.period_end.desc())
        )
    ).tuples()
    out: dict[str, FeeSuggestion] = {}
    for statement, account in rows:
        if account.id in tracked or account.id in out:
            continue
        parsed_lines = [_line_from_json(item) for item in statement.lines_json or []]
        charged = next(
            (
                line[1]
                for line in parsed_lines
                if line is not None and line[0] == "annual_fee" and line[1] is not None
            ),
            statement.period_end,
        )
        if charged is None:
            continue
        out[account.id] = FeeSuggestion(
            account_id=account.id,
            account_name=account.name,
            institution=account.institution,
            amount_minor=statement.annual_fee_minor,
            charged_on=charged,
        )
    return list(out.values())
