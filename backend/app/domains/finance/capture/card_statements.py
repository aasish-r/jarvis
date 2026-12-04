"""Card statement emails -> facts on the card account (#528, #543).

Follows the CAS pass (``cas_import``, ADR-0055 Addendum #6) step for step:

1. **Queue.** Gmail evidence signed by any bank on ``trust.BANK_DKIM_DOMAINS`` (DKIM),
   carrying a PDF and reading as a card statement, gets one ``finance_card_statements``
   row (``pending``) from the email pass's statement hook or from :func:`discover`. Its
   ``issuer`` is the signer's display name ("SBI", "Axis Bank"). One row per evidence
   record: idempotent.
2. **Read, then commit.** Pending rows, each card's remembered format and the owner's
   private facts are read, and the candidate passwords built in memory
   (``unlock.prepare``), before any network call; the transaction commits first.
3. **Fetch** each PDF (``gmail_client.fetch_attachment``, in a thread) and **open** it
   in a thread under a timeout (``cas_pdf``). When nothing opens it, the resolver may
   look the issuer's format up on the web once and retry the same bytes
   (``unlock.Unlock.research``). The first PDF that opens is **read by the model**
   (``card_reader``, ADR-0057 Addendum): one call, the owner's private facts and card
   numbers masked first, and code grounds every fact in the text. There is no parser
   per bank. The bytes and the text are discarded; only the facts are written.
4. **Write** one statement's outcome and commit. A Gmail or model error costs one
   attempt; after :data:`MAX_ATTEMPTS` the statement is ``failed``.

**Passwords** come from the statement unlock resolver (``unlock``, #543): the format
remembered on the card, the issuer's verified formats, researched candidates, then
the card's own private ``statement_password``. The id of the format that worked is
stored on the card account; the derived password never is. When nothing opens the
PDF the statement waits as ``needs_password`` / ``wrong_password`` with a
``waiting_on`` (the one missing fact, or the password with every format tried), which
the bell mirrors. A statement is retried only when the owner answers; there is no
retry loop.

**Facts, not ledger rows.** A statement never books or changes an Expense. Its fee
and cashback lines are kept as facts and matched, at read time, to the rows alerts
already captured (including #527's cashback-flagged refunds) so nothing counts
twice (:func:`card_facts`). A fee suggests the card's yearly fee Bill
(:func:`fee_suggestions`, surfaced through ``service.suggested_bills``). Reward points
are a balance only.

Nothing here logs a body, a figure, a private fact or a password.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import telemetry
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import LLMCall
from app.domains.finance.capture import (
    accounts,
    card_reader,
    cas_import,
    cas_pdf,
    gmail_client,
    recipes,
    statement_patterns,
    trust,
    unlock,
)
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.capture.unlock_contract import FormatResearcher, dump_waiting_on
from app.domains.finance.models import FinanceAccount, FinanceBill, FinanceTransaction
from app.domains.memory.private import private_values

logger = logging.getLogger(__name__)

TELEMETRY_PURPOSE = "finance_card_statement"
BODY_CHARS = 4_000
PASS_LIMIT = 4
PASS_BUDGET_SECONDS = 90.0
PDF_TIMEOUT_SECONDS = 60.0
MAX_ATTEMPTS = 3
MATCH_DAYS = 5
_CARD_RE = re.compile(r"\bcard\b|\bcredit\s*card\b", re.IGNORECASE)
_STATEMENT_RE = re.compile(r"\bstatement\b|\be-?stmt\b|\bbill\b", re.IGNORECASE)
_VISIBLE_QUESTIONS = ("needs_password", "wrong_password")

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- Discovery ----------------------------------------------------------------


def issuer_of(record: FinanceSourceRecord) -> str | None:
    """The bank that signed the mail (its display name), else ``None``: only a bank on
    ``BANK_DKIM_DOMAINS`` may state a card's facts."""
    return bank_signer(record.dkim_domain)


def bank_signer(dkim_domain: str | None) -> str | None:
    if trust.sender_class(dkim_domain) != "bank":
        return None
    return trust.institution_for_domain(dkim_domain)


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


def _hint(record: FinanceSourceRecord) -> tuple[str | None, str | None]:
    """The card's last four from the email's subject, filenames or body (in memory),
    and, failing that, the last two digits a filename masks the card down to (HDFC)."""
    names = [str(item.get("filename") or "") for item in cas_import.pdf_attachments(record)]
    body = ""
    if record.raw_body_encrypted:
        try:
            body = decrypt_body(record.raw_body_encrypted)[:4000]
        except Exception:  # noqa: BLE001 - unreadable evidence is just "no hint"
            body = ""
    last4 = card_reader.card_last4(record.subject, *names, body)
    return last4, None if last4 else card_reader.card_tail2(record.subject, *names)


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
    db: AsyncSession,
    user_id: str,
    institution: str,
    last4: str | None,
    *,
    tail2: str | None = None,
) -> FinanceAccount | None:
    """The owner's card for this institution and last four, discovered if new.

    With only the last two digits (``tail2``), the one live card at that issuer ending
    in them; two digits never discover a card. With no digits, the owner's only live
    card at that issuer. With several candidates, ``None`` (the statement then says it
    cannot tell which card it is for). ``None`` too when the owner archived that card.
    """
    if last4:
        return await accounts.discover_account(
            db, user_id, institution=institution, last4=last4, kind="credit_card"
        )
    cards = await _live_cards(db, user_id, institution)
    if tail2:
        cards = [card for card in cards if (card.last4 or "").endswith(tail2)]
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
    sender: str | None = None
    subject: str | None = None
    # In memory for this one pass; never logged (repr hidden) or stored.
    body: str = field(default="", repr=False)
    redactions: card_reader.Redactions | None = field(default=None, repr=False, compare=False)
    unlock: unlock.Unlock | None = field(default=None, repr=False, compare=False)


def _candidates(job: Job) -> list[tuple[str, str]]:
    return job.unlock.candidates() if job.unlock is not None else []


def _locked_status(job: Job) -> str:
    """``wrong_password`` when the card's own typed password was tried and failed."""
    own = job.unlock is not None and job.unlock.has_own_password
    return "wrong_password" if own else "needs_password"


@dataclass(frozen=True)
class ReadOutcome:
    parsed: card_reader.ParsedCardStatement | None
    status: str | None
    opened_with: str | None = None
    calls: tuple = ()


def _open(data: bytes, candidates: list[tuple[str, str]]) -> cas_pdf.PdfText:
    return cas_pdf.open_statement(data, candidates)


async def _open_or_research(job: Job, data: bytes, seconds: float) -> cas_pdf.PdfText:
    """Open with every known password; when none works, research the issuer's format
    once and retry the same bytes with what it found."""

    async def attempt(candidates: list[tuple[str, str]]) -> cas_pdf.PdfText:
        return await asyncio.wait_for(asyncio.to_thread(_open, data, candidates), seconds)

    try:
        return await attempt(_candidates(job))
    except (cas_pdf.PdfPasswordRequired, cas_pdf.PdfWrongPassword):
        extra = await job.unlock.research() if job.unlock is not None else []
        if not extra:
            raise
        return await attempt(extra)


class ModelReadError(Exception):
    """The PDF opened but the model read failed. Carries only the id of the format that
    opened it (never a password) so the pass still records the unlock."""

    def __init__(self, opened_with: str | None, error: str):
        super().__init__(error)
        self.opened_with = opened_with
        self.error = error


async def read_statement(
    fetcher,
    token: str,
    job: Job,
    llm: LLMClient,
    user_id: str | None = None,
    *,
    timeout: float | None = None,
) -> ReadOutcome:
    """Fetch and open ``job``'s PDFs; each that opens is read by the model, and the first
    that reads as a card statement wins.

    A PDF that opens but is not a statement (a "Most Important Terms" leaflet) is kept
    only as a low-ranked fallback and the remaining attachments are still tried, so a
    locked statement after it still reaches ``needs_password``. Gmail errors propagate
    for the caller's attempt counter; a model error raises :class:`ModelReadError`.
    """
    fallback: ReadOutcome | None = None
    rank = {"wrong_password": 3, "needs_password": 2, "not_statement": 1, "unreadable": 0}
    seconds = timeout if timeout is not None else PDF_TIMEOUT_SECONDS
    calls: list = []
    for attachment in job.attachments:
        data = await asyncio.to_thread(
            fetcher,
            token,
            job.message_id,
            str(attachment["attachment_id"]),
            part_id=str(attachment.get("part_id") or ""),
        )
        try:
            pdf = await _open_or_research(job, data, seconds)
        except (cas_pdf.PdfPasswordRequired, cas_pdf.PdfWrongPassword):
            outcome = ReadOutcome(parsed=None, status=_locked_status(job))
        except (cas_pdf.PdfUnreadable, TimeoutError):
            outcome = ReadOutcome(parsed=None, status="unreadable")
        else:
            opened_with = pdf.opened_with
            try:
                with telemetry.llm_call_scope(
                    TELEMETRY_PURPOSE, user_id=user_id, sink=calls.append
                ):
                    parsed = await card_reader.read_statement(
                        llm,
                        issuer=job.issuer,
                        sender=job.sender,
                        subject=job.subject,
                        received_at=job.received_at,
                        body=job.body,
                        pdf_text=pdf.text,
                        redactions=job.redactions,
                    )
            except Exception as exc:  # noqa: BLE001 - surfaced with the opening format
                raise ModelReadError(opened_with, type(exc).__name__) from exc
            finally:
                del pdf  # the text lives only for this call
            outcome = ReadOutcome(
                parsed=parsed,
                status=None if parsed.is_statement else "not_statement",
                opened_with=opened_with,
            )
            if parsed.is_statement:
                return ReadOutcome(
                    parsed=parsed, status=None, opened_with=opened_with, calls=tuple(calls)
                )
        finally:
            del data  # the bytes live only for this call
        if (
            fallback is None
            or rank[outcome.status or "unreadable"] > rank[fallback.status or "unreadable"]
        ):
            fallback = outcome
    fallback = fallback or ReadOutcome(parsed=None, status="unreadable")
    return ReadOutcome(
        parsed=fallback.parsed,
        status=fallback.status,
        opened_with=fallback.opened_with,
        calls=tuple(calls),
    )


# --- The pass ----------------------------------------------------------------------


def format_issuer(statement: FinanceCardStatement, institution: str) -> str:
    """The issuer key a card's formats are stored, learned and researched under."""
    return institution or statement.issuer


async def pending_jobs(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int,
    session: unlock.ResearchSession | None = None,
    only: frozenset[str] | None = None,
) -> list[Job]:
    query = (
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
    if only is not None:
        query = query.where(FinanceCardStatement.id.in_(only))
    rows = (await db.execute(query)).tuples()
    rows = list(rows)
    if not rows:
        return []
    private = await private_values(db, user_id)
    redactions = card_reader.Redactions.from_private(private)
    jobs: list[Job] = []
    for statement, record in rows:
        institution = trust.institution_for_domain(record.dkim_domain) or ""
        account = None
        if statement.account_id:
            account = await db.get(FinanceAccount, statement.account_id)
        if account is None:
            last4, tail2 = _hint(record)
            account = await resolve_card(db, user_id, institution, last4, tail2=tail2)
            if account is not None:
                statement.account_id = account.id
        # With no card known yet, card-bound formats try each last-4 the owner saved.
        account_id = account.id if account is not None else None
        resolver = await unlock.prepare(
            db,
            session,
            kind="card",
            issuer=format_issuer(statement, institution),
            private=private,
            # Seeds stay keyed "hdfc"/"icici"; a bank with no seed has none.
            issuer_seed=recipes.seed_for_issuer(
                statement_patterns.issuer_for_institution(institution) or statement.issuer
            ),
            remembered=account.statement_pattern_id if account is not None else None,
            account_id=account_id,
            institution=institution or None,
            context=recipes.Context(card_last4=account.last4 if account is not None else None),
            own=unlock.own_password(private, account_id),
        )
        jobs.append(
            Job(
                statement_id=statement.id,
                issuer=statement.issuer,
                institution=institution,
                message_id=record.external_message_id,
                received_at=record.received_at,
                attachments=cas_import.pdf_attachments(record),
                account_id=account_id,
                sender=record.sender,
                subject=record.subject,
                body=_decrypted_body(record),
                redactions=redactions,
                unlock=resolver,
            )
        )
    await db.flush()
    return jobs


def _decrypted_body(record: FinanceSourceRecord) -> str:
    if not record.raw_body_encrypted:
        return ""
    try:
        return decrypt_body(record.raw_body_encrypted)[:BODY_CHARS]
    except Exception:  # noqa: BLE001 - an unreadable body is just no body
        return ""


_NOTES = {
    # pragma: allowlist nextline secret
    "needs_password": "Encrypted: no known password format opens it yet.",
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
        statement.note = f"The statement could not be fetched or read ({error})."[:255]
        statement.processed_at = _utcnow()
    await db.flush()


async def _sync_bell(db: AsyncSession, user_id: str) -> None:
    """Mirror what locked statements wait on into the bell; never costs the import."""
    await unlock.sync_bell(db, user_id)


async def _record_unlock(db: AsyncSession, user_id: str, job: Job, opened_with: str | None):
    """Store this pass's research and the format that opened the PDF, even though the
    read failed; a failure here never costs the attempt bookkeeping."""
    if job.unlock is None:
        return
    try:
        statement = await db.get(FinanceCardStatement, job.statement_id)
        account_id = (
            statement.account_id
            if statement is not None and statement.user_id == user_id
            else job.account_id
        ) or job.account_id
        account = await db.get(FinanceAccount, account_id) if account_id else None
        if account is not None and account.user_id != user_id:
            account = None
        await job.unlock.record(db, opened_with, account)
        await db.flush()
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        logger.warning(
            "finance card statement unlock record failed user=%s statement=%s error=%s",
            user_id,
            job.statement_id,
            type(exc).__name__,
        )


async def _apply(db: AsyncSession, user_id: str, job: Job, outcome: ReadOutcome) -> str:
    statement = await db.get(FinanceCardStatement, job.statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return "skipped"
    parsed = outcome.parsed
    for call in outcome.calls:
        db.add(LLMCall(**asdict(call)))
    if job.unlock is not None:
        # Research results are kept even when the statement stays locked (once a week).
        await job.unlock.record(db, None)
    if parsed is None or not parsed.is_statement:
        status = outcome.status or "unreadable"
        await _finish(db, user_id, job.statement_id, status, _NOTES[status])
        locked = status in _VISIBLE_QUESTIONS and job.unlock is not None
        statement.waiting_on = dump_waiting_on(job.unlock.waiting_on()) if locked else None
        await db.flush()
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
            "Could not tell which card this statement is for: it names no last 4 digits.",
        )
        return "unreadable"
    statement.account_id = account.id
    statement.waiting_on = None
    if job.unlock is not None:
        await job.unlock.record(db, outcome.opened_with, account)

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
    llm: LLMClient | None = None,
    fetcher=gmail_client.fetch_attachment,
    limit: int = PASS_LIMIT,
    budget_seconds: float = PASS_BUDGET_SECONDS,
    researcher: FormatResearcher | None | object = unlock.DEFAULT,
    only: frozenset[str] | None = None,
) -> CardReport:
    """One bounded card-statement pass for one owner (at most ``limit`` model reads).

    ``researcher`` looks up an unknown issuer's password format (``None``: no research;
    the default is the production researcher when one is configured). ``only`` limits
    the pass to those statement ids (an answer's inline pass); others stay pending.
    """
    if user_id in _in_flight:
        return CardReport(status="busy")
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
            only=only,
        )
    finally:
        _in_flight.discard(user_id)


async def _process(
    db: AsyncSession,
    user_id: str,
    *,
    llm: LLMClient | None = None,
    fetcher,
    limit: int,
    budget: float,
    session: unlock.ResearchSession | None = None,
    only: frozenset[str] | None = None,
) -> CardReport:
    report = CardReport()
    report.discovered = await discover(db, user_id)
    jobs = await pending_jobs(db, user_id, limit=limit, session=session, only=only)
    token = await cas_import.gmail_token(db, user_id) if jobs else None
    # End the read transaction: the network and model calls must not hold the writer.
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
            llm = llm or get_llm_client(settings.extraction_model)
            outcome = await read_statement(fetcher, token, job, llm, user_id)
        except gmail_client.GmailReauthRequired:
            report.status = "reauth_required"
            break
        except ModelReadError as exc:
            # The PDF opened: keep what opened it before the attempt is counted.
            logger.warning(
                "finance card statement read failed user=%s statement=%s error=%s",
                user_id,
                job.statement_id,
                exc.error,
            )
            await _record_unlock(db, user_id, job, exc.opened_with)
            await _note_failure(db, user_id, job.statement_id, exc.error)
            await db.commit()
            report.count("retry")
            continue
        except Exception as exc:  # noqa: BLE001 - one statement costs one attempt
            logger.warning(
                "finance card statement read failed user=%s statement=%s error=%s",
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
