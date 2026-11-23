"""CAS emails → holdings: fetch, decrypt, parse, replace (#359).

The pass runs right after the email-extraction pass (``processor.run_after_sync``)
and again whenever the owner saves a CAS password:

1. **Queue.** Gmail evidence whose DKIM domain is on ``cas.CAS_DKIM_DOMAINS``,
   that carries a PDF, and that triage or the model read as a statement gets
   one ``finance_cas_statements`` row (``pending``) from the email pass's
   statement hook (``processor.handle_statement`` → :func:`register`). The pass
   also discovers CAS mail not yet routed (subject or attachment name says CAS),
   so it never waits on extraction. One row per evidence record: idempotent.
2. **Read, then commit.** Pending rows, the Gmail credential and the owner's
   private facts are read, the candidate passwords built in memory
   (``unlock.prepare``), and the transaction committed *before* any network call.
3. **Fetch** each PDF attachment (``gmail_client.fetch_attachment``, in a
   thread), **decrypt, extract and parse** it in a thread under
   :data:`PDF_TIMEOUT_SECONDS` (``cas_pdf`` + ``cas_parser``). The first
   attachment that reads as a CAS wins. The bytes are never stored.
4. **Write** one statement's outcome and commit: ``needs_password`` /
   ``wrong_password`` / ``unreadable`` / ``not_cas``, or ``ok`` with its holdings
   replacing its scope's snapshot (``holdings.replace_snapshot``), ``superseded``
   when a newer statement already holds them, or ``suspect`` when it looks
   partial and would shrink the snapshot by more than half.

**Passwords** come from the statement unlock resolver (``unlock``, #543).
Depository statements (NSDL/CDSL) usually open by the PAN; registrar statements
(CAMS/KFintech) by a password the owner chose. Each statement tries the empty
password, the CAS formats (``recipes.CARD_SEED["cas"]``: the PAN, then any verified
or researched format for that CAS issuer), then its own scope's private
``statement_password`` (the depository one also stripped and in capitals; the
registrar one exactly as typed), then the other scope's. A statement that stays
locked gets a ``waiting_on`` the bell mirrors.

**Bounded.** At most :data:`PASS_LIMIT` statements and :data:`PASS_BUDGET_SECONDS`
per owner per pass, so the serial Gmail sync loop over owners is never held up
for long. A timed-out PDF is ``unreadable`` (its worker thread finishes on its
own). A transient Gmail failure costs that statement one attempt (``failed``
after :data:`MAX_ATTEMPTS`); a revoked grant stops the pass. Nothing here logs
a body, a password or a holding.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import holdings
from app.domains.finance.capture import cas_pdf, gmail_client, recipes, unlock
from app.domains.finance.capture.cas import cas_kind_for_domain, looks_like_cas, scope_of
from app.domains.finance.capture.cas_parser import ParsedStatement, parse_cas_text
from app.domains.finance.capture.crypto import decrypt_secret, encrypt_secret
from app.domains.finance.capture.models import (
    FinanceCasStatement,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.capture.unlock_contract import FormatResearcher, dump_waiting_on
from app.domains.finance.models import (
    DEFAULT_BUFFER_MINOR,
    DEFAULT_CURRENCY,
    DEFAULT_PAYDAY_DAY,
    FinanceSettings,
)
from app.domains.finance.schemas import CasScopeState, CasState
from app.domains.memory.private import (
    PrivateFacts,
    forget_private,
    private_state,
    private_values,
    set_private,
)

logger = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"
SCOPES = ("depository", "rta")
PASS_LIMIT = 3
PASS_BUDGET_SECONDS = 90.0
PDF_TIMEOUT_SECONDS = 60.0
MAX_ATTEMPTS = 3
# A statement's stated date further than this from the email is not believed;
# the snapshot is then dated by the email instead.
AS_OF_WINDOW_BEFORE = timedelta(days=400)
AS_OF_WINDOW_AFTER = timedelta(days=1)
# Statuses the owner sees as the CAS state (superseded/suspect/not_cas/failed
# are history: the snapshot they would have replaced is still shown).
_VISIBLE_STATUSES = ("pending", "needs_password", "wrong_password", "unreadable", "ok")
_RETRY_ON_PASSWORD = ("needs_password", "wrong_password")
_PASSWORD_COLUMNS = {
    "depository": "cas_depository_password_encrypted",
    "rta": "cas_rta_password_encrypted",
}

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass
class CasReport:
    status: str = "done"  # done | busy | no_connection | reauth_required | budget
    discovered: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def count(self, status: str) -> None:
        self.by_status[status] = self.by_status.get(status, 0) + 1


@dataclass(frozen=True)
class Job:
    statement_id: str
    cas_kind: str
    message_id: str
    received_at: datetime | None
    attachments: tuple[dict, ...]
    # Built in memory for this one pass; never logged (repr hidden) or stored.
    unlock: unlock.Unlock | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class ReadOutcome:
    """What reading one statement's attachments came to (no text kept)."""

    parsed: ParsedStatement | None
    status: str | None  # a terminal status when nothing parsed
    opened_with: str | None = None
    encrypted: bool = False
    pages: int = 0
    chars: int = 0


# --- Passwords ----------------------------------------------------------------


async def _settings_row(db: AsyncSession, user_id: str) -> FinanceSettings | None:
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    return result.scalar_one_or_none()


def _private_scope(scope: str) -> str:
    """The private ``statement_password`` scope of a CAS scope (``cas:depository``)."""
    return f"cas:{scope}"


def _scope_passwords(private: PrivateFacts) -> dict[str, str]:
    found: dict[str, str] = {}
    for scope in SCOPES:
        password = private.statement_password.get(_private_scope(scope))
        if password:
            found[scope] = password
    return found


async def stored_passwords(db: AsyncSession, user_id: str) -> dict[str, str]:
    """{scope: password} for the scopes with a saved private ``statement_password``."""
    return _scope_passwords(await private_values(db, user_id))


def _variants(scope: str, password: str) -> list[str]:
    if scope == "depository":
        # The PAN in capitals; an owner may type it in lower case or with spaces.
        options = [password, password.strip(), password.strip().upper()]
    else:
        options = [password]  # an owner-chosen password is used exactly as typed
    return list(dict.fromkeys(option for option in options if option))


def password_candidates(scope: str, passwords: dict[str, str]) -> list[tuple[str, str]]:
    """(label, password) to try: this scope's first, then the other scope's."""
    order = [scope, *(other for other in SCOPES if other != scope)]
    candidates: list[tuple[str, str]] = []
    for each in order:
        if each in passwords:
            candidates += [(each, variant) for variant in _variants(each, passwords[each])]
    return candidates


async def set_password(db: AsyncSession, user_id: str, scope: str, password: str | None) -> bool:
    """Store (or with ``None``/``""`` clear) one scope's password; ``True`` when set.

    The password is stored exactly as given, as the scope's private
    ``statement_password`` (``cas:depository`` / ``cas:rta``, #543; the old settings
    column is kept in step until it is dropped). Saving one puts every statement
    that was waiting for a password (or had a wrong one) back to ``pending``:
    statements try both scopes' passwords, so any of them may open now.
    """
    if scope not in _PASSWORD_COLUMNS:
        raise ValueError("unknown CAS password scope")
    stored = bool(password) and bool(password.strip())
    if stored:
        await set_private(db, user_id, "statement_password", _private_scope(scope), password)
    else:
        await forget_private(db, user_id, "statement_password", _private_scope(scope))
    row = await _settings_row(db, user_id)
    if row is None:
        row = FinanceSettings(
            user_id=user_id,
            payday_day=DEFAULT_PAYDAY_DAY,
            buffer_minor=DEFAULT_BUFFER_MINOR,
            currency=DEFAULT_CURRENCY,
        )
        db.add(row)
    setattr(row, _PASSWORD_COLUMNS[scope], encrypt_secret(password) if stored else None)
    if stored:
        await db.execute(
            update(FinanceCasStatement)
            .where(
                FinanceCasStatement.user_id == user_id,
                FinanceCasStatement.status.in_(_RETRY_ON_PASSWORD),
            )
            .values(status="pending", attempts=0, note=None)
        )
    await db.flush()
    write_effect(EffectResource.finance)
    return stored


async def cas_state(db: AsyncSession, user_id: str) -> CasState:
    saved = {
        fact.scope
        for fact in await private_state(db, user_id)
        if fact.field == "statement_password" and fact.scope
    }
    result = await db.execute(
        select(FinanceCasStatement)
        .where(
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status.in_(_VISIBLE_STATUSES),
        )
        .order_by(FinanceCasStatement.received_at.desc(), FinanceCasStatement.created_at.desc())
    )
    latest: dict[str, FinanceCasStatement] = {}
    for statement in result.scalars().all():
        latest.setdefault(scope_of(statement.cas_kind), statement)

    def scope_state(scope: str) -> CasScopeState:
        statement = latest.get(scope)
        day: date | None = None
        if statement is not None:
            day = statement.as_of or (
                statement.received_at.date() if statement.received_at else None
            )
        return CasScopeState(
            password_set=_private_scope(scope) in saved,
            status=statement.status if statement is not None else "none",
            statement_date=day,
        )

    return CasState(depository=scope_state("depository"), rta=scope_state("rta"))


# --- Discovery ----------------------------------------------------------------


def pdf_attachments(record: FinanceSourceRecord) -> tuple[dict, ...]:
    try:
        items = json.loads(record.attachments_json or "[]")
    except ValueError:
        return ()
    return tuple(
        item
        for item in items
        if isinstance(item, dict)
        and item.get("attachment_id")
        and (
            str(item.get("mime", "")).lower() == "application/pdf"
            or str(item.get("filename", "")).lower().endswith(".pdf")
        )
    )


def is_cas_record(record: FinanceSourceRecord, *, kind: str | None = None) -> bool:
    attachments = pdf_attachments(record)
    if not attachments or cas_kind_for_domain(record.dkim_domain) is None:
        return False
    names = tuple(str(item.get("filename") or "") for item in attachments)
    return looks_like_cas(kind or record.kind, record.subject, names)


async def register(
    db: AsyncSession, user_id: str, record: FinanceSourceRecord, *, kind: str | None = None
) -> bool:
    """Queue one evidence record as a ``pending`` statement if it is a trusted CAS.

    Called by the email pass's statement hook (``processor.handle_statement``,
    inside its write transaction: no network here) and by :func:`discover`.
    Idempotent per record.
    """
    if record.user_id != user_id or record.source != GMAIL_SOURCE:
        return False
    if not is_cas_record(record, kind=kind):
        return False
    existing = await db.execute(
        select(FinanceCasStatement.id).where(FinanceCasStatement.source_record_id == record.id)
    )
    if existing.scalar_one_or_none() is not None:
        return False
    db.add(
        FinanceCasStatement(
            user_id=user_id,
            source_record_id=record.id,
            cas_kind=cas_kind_for_domain(record.dkim_domain),
            status="pending",
            received_at=record.received_at,
        )
    )
    await db.flush()
    return True


async def discover(db: AsyncSession, user_id: str) -> int:
    """Queue every CAS email not yet queued (the statement hook's backstop)."""
    known = select(FinanceCasStatement.source_record_id).where(
        FinanceCasStatement.user_id == user_id
    )
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == GMAIL_SOURCE,
            FinanceSourceRecord.attachments_json.is_not(None),
            FinanceSourceRecord.dkim_domain.is_not(None),
            FinanceSourceRecord.id.not_in(known),
        )
    )
    created = 0
    for record in result.scalars().all():
        created += int(await register(db, user_id, record))
    return created


# --- Reading one statement ----------------------------------------------------


def _open_and_parse(data: bytes, candidates: list[tuple[str, str]]):
    pdf = cas_pdf.open_statement(data, candidates)
    return pdf, parse_cas_text(pdf.text)


async def read_statement(
    fetcher,
    token: str,
    job: Job,
    passwords: dict[str, str],
    *,
    timeout: float | None = None,
) -> ReadOutcome:
    """Fetch, open and parse ``job``'s PDFs; the first one that reads as a CAS wins.

    With ``job.unlock`` the resolver's passwords are tried (and, on a miss, the CAS
    issuer's format researched once); without it, ``passwords`` (``{scope: password}``).
    Gmail errors propagate for the caller's attempt counter.
    """
    resolver = job.unlock
    candidates = (
        resolver.candidates()
        if resolver is not None
        else password_candidates(scope_of(job.cas_kind), passwords)
    )
    seconds = timeout if timeout is not None else PDF_TIMEOUT_SECONDS

    async def attempt(data: bytes, tries: list[tuple[str, str]]):
        return await asyncio.wait_for(asyncio.to_thread(_open_and_parse, data, tries), seconds)

    fallback: ReadOutcome | None = None
    rank = {"wrong_password": 3, "needs_password": 2, "not_cas": 1, "unreadable": 0}
    for attachment in job.attachments:
        data = await asyncio.to_thread(
            fetcher,
            token,
            job.message_id,
            str(attachment["attachment_id"]),
            part_id=str(attachment.get("part_id") or ""),
        )
        try:
            try:
                pdf, parsed = await attempt(data, candidates)
            except (cas_pdf.PdfPasswordRequired, cas_pdf.PdfWrongPassword):
                extra = await resolver.research() if resolver is not None else []
                if not extra:
                    raise
                pdf, parsed = await attempt(data, extra)
        except cas_pdf.PdfPasswordRequired:
            outcome = ReadOutcome(parsed=None, status="needs_password", encrypted=True)
        except cas_pdf.PdfWrongPassword:
            # Only the other scope's password was tried: this scope's is missing.
            missing = scope_of(job.cas_kind) not in passwords
            status = "needs_password" if missing else "wrong_password"
            outcome = ReadOutcome(parsed=None, status=status, encrypted=True)
        except (cas_pdf.PdfUnreadable, TimeoutError):
            outcome = ReadOutcome(parsed=None, status="unreadable")
        else:
            outcome = ReadOutcome(
                parsed=parsed,
                status=None if parsed.is_cas else "not_cas",
                opened_with=pdf.opened_with,
                encrypted=pdf.encrypted,
                pages=pdf.pages,
                chars=len(pdf.text),
            )
            if parsed.is_cas:
                return outcome
        finally:
            del data  # the bytes live only for this call
        if (
            fallback is None
            or rank[outcome.status or "unreadable"] > rank[fallback.status or "unreadable"]
        ):
            fallback = outcome
    return fallback or ReadOutcome(parsed=None, status="unreadable")


# --- The pass -----------------------------------------------------------------


def _bounded_as_of(value: date | None, received_at: datetime | None) -> date | None:
    if received_at is None:
        return value
    received = received_at.date()
    low, high = received - AS_OF_WINDOW_BEFORE, received + AS_OF_WINDOW_AFTER
    if value is not None and low <= value <= high:
        return value
    return received


async def _finish(
    db: AsyncSession, user_id: str, statement_id: str, status: str, note: str
) -> FinanceCasStatement | None:
    statement = await db.get(FinanceCasStatement, statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return None
    statement.status = status
    statement.note = note[:255]
    statement.processed_at = _utcnow()
    await db.flush()
    write_effect(EffectResource.finance)
    return statement


async def _note_failure(db: AsyncSession, user_id: str, statement_id: str, error: str) -> None:
    statement = await db.get(FinanceCasStatement, statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return
    statement.attempts = (statement.attempts or 0) + 1
    if statement.attempts >= MAX_ATTEMPTS:
        statement.status = "failed"
        statement.note = f"Gmail would not return the statement ({error})."[:255]
        statement.processed_at = _utcnow()
    await db.flush()


_NOTES = {
    "needs_password": "Encrypted: save the CAS password.",  # pragma: allowlist secret
    "wrong_password": "No saved CAS password opens it.",  # pragma: allowlist secret
    "unreadable": "The statement PDF could not be read.",
    "not_cas": "The attachment is not a consolidated account statement.",
}


async def pending_jobs(db: AsyncSession, user_id: str, *, limit: int) -> list[Job]:
    rows = (
        await db.execute(
            select(FinanceCasStatement, FinanceSourceRecord)
            .join(
                FinanceSourceRecord, FinanceSourceRecord.id == FinanceCasStatement.source_record_id
            )
            .where(
                FinanceCasStatement.user_id == user_id,
                FinanceCasStatement.status == "pending",
                FinanceSourceRecord.user_id == user_id,
            )
            # Newest first: the current snapshot lands before the backlog.
            .order_by(FinanceCasStatement.received_at.desc())
            .limit(limit)
        )
    ).tuples()
    return [
        Job(
            statement_id=statement.id,
            cas_kind=statement.cas_kind,
            message_id=record.external_message_id,
            received_at=record.received_at,
            attachments=pdf_attachments(record),
        )
        for statement, record in rows
    ]


async def gmail_token(db: AsyncSession, user_id: str) -> str | None:
    connection = (
        await db.execute(
            select(FinanceGmailConnection).where(FinanceGmailConnection.user_id == user_id)
        )
    ).scalar_one_or_none()
    if connection is None or connection.status != "active":
        return None
    try:
        return decrypt_secret(connection.refresh_token_encrypted)
    except Exception:  # noqa: BLE001 - the Gmail sync owns the reauth lifecycle
        return None


async def process_statements(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=gmail_client.fetch_attachment,
    limit: int = PASS_LIMIT,
    budget_seconds: float = PASS_BUDGET_SECONDS,
    researcher: FormatResearcher | None | object = unlock.DEFAULT,
) -> CasReport:
    """One bounded holdings-import pass for one owner.

    ``researcher`` looks up a CAS issuer's password format (``None``: no research;
    the default is the production researcher when one is configured).
    """
    if user_id in _in_flight:
        return CasReport(status="busy")
    _in_flight.add(user_id)
    try:
        session = unlock.ResearchSession(unlock.resolve_researcher(researcher))
        return await _process(
            db, user_id, fetcher=fetcher, limit=limit, budget=budget_seconds, session=session
        )
    finally:
        _in_flight.discard(user_id)


def own_passwords(scope: str, passwords: dict[str, str]) -> list[tuple[str, str]]:
    """The saved CAS passwords to try after the formats, labelled by the private scope:
    this scope's first (with its variants), then the other's."""
    return [
        (_private_scope(label), password)
        for label, password in password_candidates(scope, passwords)
    ]


async def _with_unlock(
    db: AsyncSession,
    session: unlock.ResearchSession | None,
    job: Job,
    private: PrivateFacts,
) -> Job:
    scope = scope_of(job.cas_kind)
    resolver = await unlock.prepare(
        db,
        session,
        kind="cas",
        issuer=unlock.CAS_ISSUERS.get(job.cas_kind, job.cas_kind),
        private=private,
        issuer_seed=recipes.seed_for_issuer("cas"),
        cas_scope=_private_scope(scope),
        own=own_passwords(scope, _scope_passwords(private)),
    )
    return replace(job, unlock=resolver)


async def _process(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher,
    limit: int,
    budget: float,
    session: unlock.ResearchSession | None = None,
) -> CasReport:
    report = CasReport()
    report.discovered = await discover(db, user_id)
    jobs = await pending_jobs(db, user_id, limit=limit)
    token = await gmail_token(db, user_id) if jobs else None
    passwords: dict[str, str] = {}
    if token:
        # Every password is built in memory from the owner's private facts (#543).
        private = await private_values(db, user_id)
        passwords = _scope_passwords(private)
        jobs = [await _with_unlock(db, session, job, private) for job in jobs]
    # End the read transaction: the network call must not hold the SQLite writer.
    await db.commit()
    if jobs and token is None:
        report.status = "no_connection"
        return report

    started = time.monotonic()
    for index, job in enumerate(jobs):
        if index and time.monotonic() - started > budget:
            report.status = "budget"  # the rest wait for the next pass
            break
        try:
            outcome = await read_statement(fetcher, token, job, passwords)
        except gmail_client.GmailReauthRequired:
            report.status = "reauth_required"
            break
        except Exception as exc:  # noqa: BLE001 - one statement costs one attempt
            logger.warning(
                "finance cas fetch failed user=%s statement=%s error=%s",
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
            await unlock.sync_bell(db, user_id)
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            logger.warning(
                "finance cas import failed user=%s statement=%s error=%s",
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
        "finance cas import user=%s discovered=%d outcomes=%s",
        user_id,
        report.discovered,
        report.by_status,
    )
    return report


async def _apply(db: AsyncSession, user_id: str, job: Job, outcome: ReadOutcome) -> str:
    parsed = outcome.parsed
    if job.unlock is not None:
        # The format that opened it becomes verified; research is kept either way.
        await job.unlock.record(db, outcome.opened_with if parsed is not None else None)
    if parsed is None or not parsed.is_cas:
        status = outcome.status or "unreadable"
        statement = await _finish(db, user_id, job.statement_id, status, _NOTES[status])
        if statement is not None:
            locked = status in _RETRY_ON_PASSWORD and job.unlock is not None
            statement.waiting_on = dump_waiting_on(job.unlock.waiting_on()) if locked else None
            await db.flush()
        return status
    if not parsed.holdings:
        # Never let a layout we cannot read wipe the snapshot we have.
        statement = await _finish(
            db, user_id, job.statement_id, "unreadable", "No holdings could be read."
        )
        if statement is not None:
            statement.unparsed_count = parsed.unparsed
        return "unreadable"
    statement = await db.get(FinanceCasStatement, job.statement_id)
    if statement is None or statement.user_id != user_id or statement.status != "pending":
        return "skipped"
    statement.waiting_on = None
    statement.as_of = _bounded_as_of(parsed.as_of, job.received_at)
    statement.unparsed_count = parsed.unparsed
    statement.processed_at = _utcnow()
    result = await holdings.replace_snapshot(
        db, user_id, statement, parsed.holdings, full=parsed.full, unparsed=parsed.unparsed
    )
    if result == "ok":
        statement.note = (
            f"{len(parsed.holdings)} holdings read"
            + (f"; {parsed.unparsed} rows could not be verified" if parsed.unparsed else "")
            + "."
        )
    write_effect(EffectResource.finance)
    return result


async def requeue(db: AsyncSession, user_id: str) -> int:
    """Put the owner's read statements back to ``pending`` (``tools cas-requeue``).

    For a parser fix to re-apply. Their holdings stay visible until each
    statement is read again; nothing is fetched here.
    """
    result = await db.execute(
        update(FinanceCasStatement)
        .where(
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status.in_(("ok", "suspect", "unreadable", "not_cas", "failed")),
        )
        .values(status="pending", attempts=0, note=None)
    )
    await db.flush()
    write_effect(EffectResource.finance)
    return int(result.rowcount or 0)


async def run_user_import(user_id: str) -> None:
    """Background target after a password save; never raises."""
    from app.core.db import async_session

    try:
        async with async_session() as db:
            await process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance cas import failed user=%s", user_id)
