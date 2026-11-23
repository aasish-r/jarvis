"""The statement unlock resolver: one way to open every locked statement (#543).

Card statements (``card_statements``), lender loan reports (``loan_report``) and
CAS statements (``cas_import``) all open a locked PDF the same way. For each
statement the pass's read phase builds an :class:`Unlock` (no network), the
network phase tries its passwords on the PDF in memory (and, on a miss, asks the
web once), and the write phase records what happened.

**Try order** (:func:`prepare`):

1. the format remembered on the account (``statement_pattern_id``);
2. the issuer's verified formats: the seed recipes (``recipes``), then the
   ``statement_formats`` rows a statement already proved (learned or researched);
3. the common fallback recipes (loans only);
4. candidate formats from web research;
5. the account's (or the CAS scope's) private ``statement_password``.

Every password is built in memory from ``memory.private.private_values`` and the
context the mail or PDF states (the card's last 4, the loan account number). Only
a format's id is ever stored.

**Research** (:meth:`Unlock.research`): when nothing opened the PDF, and either
the issuer has no format of its own or every one of them was built and failed, and
the issuer and kind were not researched in :data:`RESEARCH_COOLDOWN`, the injected
:class:`~unlock_contract.FormatResearcher` is asked once per pass (the request is
the issuer's display name and the document kind, nothing else). The recipes it
returns are audited (:func:`audit`), built and tried on the same bytes straight
away, and stored as ``candidate`` formats; a run that found nothing leaves a
``failed`` marker row so the issuer is not looked up again within the week.

**Write** (:meth:`Unlock.record`): the format that opened the PDF becomes
``verified`` and the account remembers it. A format that never opened a PDF never
becomes ``verified``. A statement that stays locked gets a ``waiting_on``
(:meth:`Unlock.waiting_on`): ``need: fact`` naming the first missing fact when a
format could be built but for that one fact, else ``need: password`` listing every
format tried (label, source and the facts used, named only). The bell mirrors it
(:func:`sync_bell`).

Nothing here logs, returns or raises with a fact, a password or a candidate:
:class:`Unlock` hides everything from ``repr``.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture import recipes
from app.domains.finance.capture.models import StatementFormat
from app.domains.finance.capture.unlock_contract import (
    MAX_RESEARCHED_TOKENS,
    FormatResearcher,
    ResearchedRecipe,
    TriedFormat,
    WaitingOnFact,
    WaitingOnPassword,
)
from app.domains.memory.private import PrivateFacts

logger = logging.getLogger(__name__)

RESEARCH_COOLDOWN = timedelta(days=7)
RESEARCH_TIMEOUT_SECONDS = 90.0
MAX_RESEARCHED = 5
LABEL_MAX = 255
SOURCE_URL_MAX = 500
# The label a statement's own typed password is tried under (never a format id).
OWN_PASSWORD_LABEL = "statement_password"  # noqa: S105  # pragma: allowlist secret
# The label of a research run that found nothing usable (a ``failed`` marker row).
NOTHING_FOUND_LABEL = "No password format found"  # pragma: allowlist secret
# Tokens a researched recipe may not use: the typed password is not a format.
_UNRESEARCHABLE = frozenset({"STATEMENT_PASSWORD"})
_FACT_FIELDS = frozenset(
    {"first_name", "last_name", "date_of_birth", "pan", "mobile", "card_last4", "customer_id"}
)
# The CAS kind -> the issuer display name its formats are keyed (and researched) by.
CAS_ISSUERS = {"nsdl": "NSDL", "cdsl": "CDSL", "cams": "CAMS", "kfintech": "KFintech"}


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- Formats ---------------------------------------------------------------------


@dataclass(frozen=True)
class Format:
    """One password format the resolver may try: a seed recipe or a stored row."""

    id: str  # the seed recipe id, or the statement_formats row id
    tokens: tuple[str, ...]
    label: str
    source_url: str | None = None
    origin: str = "seed"  # seed | research | learned
    status: str = "verified"  # verified | candidate

    @property
    def recipe(self) -> recipes.Recipe:
        return recipes.Recipe(self.id, self.tokens)

    @property
    def fields_used(self) -> list[str]:
        out: list[str] = []
        for name in self.tokens:
            token = recipes.TOKENS.get(name)
            if token is not None and token.field and token.field not in out:
                out.append(token.field)
        return out

    @classmethod
    def seed(cls, recipe: recipes.Recipe) -> Format:
        return cls(id=recipe.id, tokens=recipe.tokens, label=recipes.label(recipe))

    @classmethod
    def from_row(cls, row: StatementFormat) -> Format:
        return cls(
            id=row.id,
            tokens=tuple(row.recipe or ()),
            label=row.label,
            source_url=row.source_url,
            origin=row.origin,
            status=row.status,
        )


def _valid_tokens(tokens: Sequence[str]) -> bool:
    return bool(tokens) and all(name in recipes.TOKENS for name in tokens)


def audit(found: Sequence[ResearchedRecipe]) -> list[ResearchedRecipe]:
    """The researched recipes worth keeping: known tokens only, at most
    :data:`~unlock_contract.MAX_RESEARCHED_TOKENS` of them, never the typed password,
    deduplicated, at most :data:`MAX_RESEARCHED`."""
    kept: list[ResearchedRecipe] = []
    seen: set[tuple[str, ...]] = set()
    for item in found or ():
        tokens = tuple(getattr(item, "tokens", ()) or ())
        if not _valid_tokens(tokens) or len(tokens) > MAX_RESEARCHED_TOKENS:
            continue
        if any(name in _UNRESEARCHABLE for name in tokens) or tokens in seen:
            continue
        seen.add(tokens)
        kept.append(item)
        if len(kept) >= MAX_RESEARCHED:
            break
    return kept


async def stored_formats(db: AsyncSession, issuer: str, kind: str) -> list[StatementFormat]:
    """The issuer's usable stored formats (verified first, then candidates), oldest first."""
    rows = (
        (
            await db.execute(
                select(StatementFormat)
                .where(
                    StatementFormat.issuer == issuer,
                    StatementFormat.kind == kind,
                    StatementFormat.status.in_(("verified", "candidate")),
                )
                .order_by(StatementFormat.created_at, StatementFormat.id)
            )
        )
        .scalars()
        .all()
    )
    usable = [row for row in rows if _valid_tokens(row.recipe or ())]
    return sorted(usable, key=lambda row: row.status != "verified")  # stable


async def research_due(
    db: AsyncSession, issuer: str, kind: str, *, now: datetime | None = None
) -> bool:
    """``True`` unless the issuer and kind were researched within :data:`RESEARCH_COOLDOWN`."""
    cutoff = (now or _utcnow()) - RESEARCH_COOLDOWN
    found = await db.execute(
        select(StatementFormat.id)
        .where(
            StatementFormat.issuer == issuer,
            StatementFormat.kind == kind,
            StatementFormat.researched_at.is_not(None),
            StatementFormat.researched_at >= cutoff,
        )
        .limit(1)
    )
    return found.first() is None


_STATUS_RANK = {"failed": 0, "candidate": 1, "verified": 2}


async def upsert_format(
    db: AsyncSession,
    *,
    issuer: str,
    kind: str,
    tokens: Sequence[str],
    origin: str,
    status: str,
    label: str | None = None,
    source_url: str | None = None,
    researched_at: datetime | None = None,
    verified_at: datetime | None = None,
    preferred_id: str | None = None,
) -> StatementFormat:
    """Insert a format, or update the one row with the same ``(issuer, kind, recipe)``.

    ``statement_formats`` has no unique constraint: this is the one writer, so seed,
    research and learning never duplicate a format. A status only ever rises
    (``failed`` < ``candidate`` < ``verified``); a missing source URL is filled in;
    ``researched_at`` / ``verified_at`` take the newer stamp. Flushes.
    """
    recipe = list(tokens)
    rows = (
        (
            await db.execute(
                select(StatementFormat)
                .where(StatementFormat.issuer == issuer, StatementFormat.kind == kind)
                .order_by(StatementFormat.created_at, StatementFormat.id)
            )
        )
        .scalars()
        .all()
    )
    row = next((r for r in rows if list(r.recipe or ()) == recipe), None)
    url = (source_url or "")[:SOURCE_URL_MAX] or None
    if row is None:
        row = StatementFormat(
            issuer=issuer,
            kind=kind,
            recipe=recipe,
            label=(label or _label(recipe))[:LABEL_MAX],
            source_url=url,
            origin=origin,
            status=status,
            researched_at=researched_at,
            verified_at=verified_at,
        )
        if preferred_id:
            row.id = preferred_id
        db.add(row)
        await db.flush()
        return row
    if _STATUS_RANK.get(status, 0) > _STATUS_RANK.get(row.status, 0):
        row.status = status
    if url and not row.source_url:
        row.source_url = url
    if researched_at and (row.researched_at is None or researched_at > row.researched_at):
        row.researched_at = researched_at
    if verified_at and row.verified_at is None:
        row.verified_at = verified_at
    await db.flush()
    return row


def _label(tokens: Sequence[str]) -> str:
    if not _valid_tokens(tokens):
        return NOTHING_FOUND_LABEL
    return recipes.label(recipes.Recipe("format", tuple(tokens)))


def order_formats(
    *,
    issuer_seed: Sequence[recipes.Recipe],
    stored: Sequence[StatementFormat],
    fallback_seed: Sequence[recipes.Recipe] = (),
    remembered: str | None = None,
) -> tuple[list[Format], frozenset[str]]:
    """Every format in try order, deduplicated by recipe, and the ids that are the issuer's own.

    The issuer's seed, then its verified rows, then the fallback, then its candidates;
    the remembered format first of all. The fallback is not the issuer's own: it does
    not keep research away.
    """
    seed = [Format.seed(r) for r in issuer_seed]
    rows = [Format.from_row(row) for row in stored]
    verified = [f for f in rows if f.status == "verified"]
    candidates = [f for f in rows if f.status != "verified"]
    fallback = [Format.seed(r) for r in fallback_seed]
    ordered: list[Format] = []
    own: set[str] = set()
    seen: set[tuple[str, ...]] = set()
    for group, is_own in ((seed, True), (verified, True), (fallback, False), (candidates, True)):
        for item in group:
            if item.tokens in seen or not _valid_tokens(item.tokens):
                continue
            seen.add(item.tokens)
            ordered.append(item)
            if is_own:
                own.add(item.id)
    if remembered:
        ordered.sort(key=lambda item: item.id != remembered)  # stable: remembered first
    return ordered, frozenset(own)


# --- Facts -------------------------------------------------------------------------


def facts_for(
    private: PrivateFacts, *, account_id: str | None = None, institution: str | None = None
) -> recipes.Facts:
    """The recipe facts for one statement, from the owner's private facts (in memory only).

    ``card_last4`` is the card's own when saved against it, else every saved one;
    ``customer_id`` is the one saved for the institution.
    """
    facts = recipes.Facts()
    for name in ("first_name", "last_name", "date_of_birth", "pan", "mobile"):
        value = getattr(private, name)
        if value is not None:
            facts[name] = value
    if account_id and account_id in private.card_last4:
        facts["card_last4"] = private.card_last4[account_id]
    elif private.card_last4s:
        facts["card_last4"] = private.card_last4s
    if institution:
        wanted = institution.casefold()
        for scope, value in private.customer_id.items():
            if scope.casefold() == wanted:
                facts["customer_id"] = value
                break
    return facts


def own_password(private: PrivateFacts, account_id: str | None) -> list[tuple[str, str]]:
    """The account's own typed password as a ``(label, password)`` try, if one is saved."""
    password = private.statement_password.get(account_id) if account_id else None
    return [(OWN_PASSWORD_LABEL, password)] if password else []


# --- Research ----------------------------------------------------------------------


def default_researcher() -> FormatResearcher | None:
    """The production researcher (``app.ai.statement_format_research``), or ``None``.

    ``None`` when that module is not there yet, builds nothing, or no model key is
    configured: a pass then simply does no research.
    """
    from app.config import settings

    if not settings.llm_api_key:
        return None
    try:
        module = importlib.import_module("app.ai.statement_format_research")
    except ImportError:
        return None
    try:
        for name in ("get_researcher", "get_format_researcher", "default_researcher"):
            factory = getattr(module, name, None)
            if callable(factory):
                built = factory()
                if built is not None and hasattr(built, "research"):
                    return built
        for name in ("StatementFormatResearcher", "WebFormatResearcher", "FormatResearcher"):
            cls = getattr(module, name, None)
            if isinstance(cls, type) and hasattr(cls, "research"):
                return cls()
    except Exception as exc:  # noqa: BLE001 - no researcher is never a capture failure
        logger.warning("statement format researcher unavailable error=%s", type(exc).__name__)
    return None


DEFAULT = object()  # process_statements' researcher default: :func:`default_researcher`


def resolve_researcher(researcher: object) -> FormatResearcher | None:
    return default_researcher() if researcher is DEFAULT else researcher  # type: ignore[return-value]


class ResearchSession:
    """One pass's research: at most one web lookup per issuer and kind.

    The read phase asks :meth:`due` (database); the network phase calls
    :meth:`lookup`, which runs the researcher once per ``(issuer, kind)`` and hands
    every later statement of the pass the same audited formats.
    """

    def __init__(self, researcher: FormatResearcher | None):
        self.researcher = researcher
        self._due: dict[tuple[str, str], bool] = {}
        self._found: dict[tuple[str, str], list[Format]] = {}
        self._running: dict[tuple[str, str], asyncio.Lock] = {}

    def __repr__(self) -> str:
        return "ResearchSession(<hidden>)"

    async def due(self, db: AsyncSession, issuer: str, kind: str) -> bool:
        if self.researcher is None or not issuer:
            return False
        key = (issuer, kind)
        if key not in self._due:
            self._due[key] = await research_due(db, issuer, kind)
        return self._due[key]

    def ran(self, issuer: str, kind: str) -> bool:
        return (issuer, kind) in self._found

    def found(self, issuer: str, kind: str) -> list[Format]:
        return list(self._found.get((issuer, kind), ()))

    async def lookup(self, issuer: str, kind: str) -> list[Format]:
        key = (issuer, kind)
        lock = self._running.setdefault(key, asyncio.Lock())
        async with lock:
            if key in self._found:
                return list(self._found[key])
            recipes_found: list[ResearchedRecipe] = []
            try:
                recipes_found = await asyncio.wait_for(
                    self.researcher.research(issuer, kind),  # type: ignore[union-attr]
                    RESEARCH_TIMEOUT_SECONDS,
                )
            except Exception as exc:  # noqa: BLE001 - research never fails a statement
                logger.warning(
                    "statement format research failed kind=%s error=%s", kind, type(exc).__name__
                )
                recipes_found = []
            formats = [
                Format(
                    id=str(uuid.uuid4()),
                    tokens=tuple(item.tokens),
                    label=_label(item.tokens),
                    source_url=(str(item.source_url or "")[:SOURCE_URL_MAX] or None),
                    origin="research",
                    status="candidate",
                )
                for item in audit(recipes_found)
            ]
            self._found[key] = formats
            return list(formats)


# --- One statement -----------------------------------------------------------------


@dataclass(eq=False, repr=False)
class Unlock:
    """Everything one locked statement needs to open, in memory for one pass.

    ``repr`` and ``str`` hide everything: it holds the owner's facts and every
    password built from them.
    """

    kind: str  # card | loan | cas
    issuer: str  # the display name its formats are keyed and researched by
    formats: list[Format]
    issuer_ids: frozenset[str]
    facts: recipes.Facts
    context: recipes.Context
    account_id: str | None = None
    cas_scope: str | None = None
    institution: str | None = None
    own: list[tuple[str, str]] = field(default_factory=list)
    research_allowed: bool = False
    session: ResearchSession | None = None
    # Built by __post_init__ and research().
    _tries: list[tuple[str, str]] = field(default_factory=list, init=False)
    _tried: list[TriedFormat] = field(default_factory=list, init=False)
    _missing: list[tuple[str, str | None]] = field(default_factory=list, init=False)
    _issuer_all_built: bool = field(default=True, init=False)
    _researched: list[Format] = field(default_factory=list, init=False)
    _research_done: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self._build(self.formats)

    def __repr__(self) -> str:
        return "Unlock(<hidden>)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    # -- building --

    def _scope_of(self, field_name: str) -> str | None | bool:
        """The scope a missing fact is asked under; ``False`` when it cannot be asked."""
        if field_name not in _FACT_FIELDS:
            return False
        if field_name == "card_last4":
            return self.account_id or False
        if field_name == "customer_id":
            return self.institution or False
        return None

    def _build(self, formats: Sequence[Format]) -> list[tuple[str, str]]:
        added: list[tuple[str, str]] = []
        seen = {password for _label, password in self._tries}
        for item in formats:
            built = recipes.build_all(item.recipe, self.facts, self.context)
            if isinstance(built, recipes.Missing):
                if built.fields and item.id in self.issuer_ids:
                    self._issuer_all_built = False
                if len(built.fields) == 1:
                    scope = self._scope_of(built.fields[0])
                    key = (built.fields[0], scope)
                    if scope is not False and key not in self._missing:
                        self._missing.append(key)  # type: ignore[arg-type]
                continue
            fresh = [password for password in built if password and password not in seen]
            for password in fresh:
                seen.add(password)
                added.append((item.id, password))
            self._tried.append(
                TriedFormat(
                    format_id=item.id,
                    label=item.label[:LABEL_MAX],
                    source_url=item.source_url,
                    fields_used=item.fields_used,  # type: ignore[arg-type]
                )
            )
        self._tries.extend(added)
        return added

    # -- the network phase --

    def candidates(self) -> list[tuple[str, str]]:
        """``(label, password)`` to try, in order: every built format, then the own password."""
        built = {password for _label, password in self._tries}
        return [*self._tries, *((label, pw) for label, pw in self.own if pw not in built)]

    @property
    def has_own_password(self) -> bool:
        return bool(self.own)

    def may_research(self) -> bool:
        """Research is allowed, not yet done, and the issuer's own formats are spent."""
        return (
            not self._research_done
            and self.research_allowed
            and self.session is not None
            and self.session.researcher is not None
            and self._issuer_all_built
        )

    async def research(self) -> list[tuple[str, str]]:
        """Look the issuer's format up once; the new ``(format_id, password)`` tries.

        Called after nothing opened the PDF. Empty when research is not allowed, found
        nothing new, or nothing it found can be built from the owner's facts.
        """
        if not self.may_research():
            return []
        self._research_done = True
        found = await self.session.lookup(self.issuer, self.kind)  # type: ignore[union-attr]
        known = {item.tokens for item in self.formats}
        fresh = [item for item in found if item.tokens not in known]
        self._researched = fresh
        return self._build(fresh)

    # -- the write phase --

    def format_by_id(self, format_id: str | None) -> Format | None:
        if not format_id:
            return None
        return next(
            (item for item in [*self.formats, *self._researched] if item.id == format_id), None
        )

    def waiting_on(
        self, *, account_id: str | None = None
    ) -> WaitingOnFact | WaitingOnPassword | None:
        """What this still-locked statement waits on (never a value).

        ``account_id`` overrides the account known when the job was built (a locked
        loan report finds its loan only when written).
        """
        account = account_id or self.account_id
        for field_name, scope in self._missing:
            return WaitingOnFact(field=field_name, scope=scope)  # type: ignore[arg-type]
        if self.cas_scope:
            return WaitingOnPassword(cas_scope=self.cas_scope, tried=list(self._tried))  # type: ignore[arg-type]
        if account:
            return WaitingOnPassword(account_id=account, tried=list(self._tried))
        return None

    async def record(self, db: AsyncSession, opened_with: str | None, account=None) -> str | None:
        """Store this pass's research and the format that opened the PDF.

        Research results are stored as ``candidate`` (a run that found nothing leaves
        a ``failed`` marker), stamped ``researched_at``. The format that opened the
        PDF becomes ``verified`` and ``account.statement_pattern_id`` remembers it.
        Returns the remembered format id, if any. Flushes.
        """
        now = _utcnow()
        stored_ids: dict[str, str] = {}
        session = self.session
        if session is not None and session.ran(self.issuer, self.kind):
            found = session.found(self.issuer, self.kind)
            for item in found:
                row = await upsert_format(
                    db,
                    issuer=self.issuer,
                    kind=self.kind,
                    tokens=item.tokens,
                    origin="research",
                    status="candidate",
                    label=item.label,
                    source_url=item.source_url,
                    researched_at=now,
                    preferred_id=item.id,
                )
                stored_ids[item.id] = row.id
            if not found:
                await upsert_format(
                    db,
                    issuer=self.issuer,
                    kind=self.kind,
                    tokens=(),
                    origin="research",
                    status="failed",
                    label=NOTHING_FOUND_LABEL,
                    researched_at=now,
                )
        opened = self.format_by_id(opened_with)
        if opened is None:
            return None
        remembered = opened.id
        if opened.origin != "seed":
            row = await upsert_format(
                db,
                issuer=self.issuer,
                kind=self.kind,
                tokens=opened.tokens,
                origin=opened.origin,
                status="verified",
                label=opened.label,
                source_url=opened.source_url,
                verified_at=now,
                preferred_id=stored_ids.get(opened.id, opened.id),
            )
            remembered = row.id
        if account is not None:
            account.statement_pattern_id = remembered
        return remembered


async def prepare(
    db: AsyncSession,
    session: ResearchSession | None,
    *,
    kind: str,
    issuer: str,
    private: PrivateFacts,
    issuer_seed: Sequence[recipes.Recipe] = (),
    fallback_seed: Sequence[recipes.Recipe] = (),
    remembered: str | None = None,
    account_id: str | None = None,
    cas_scope: str | None = None,
    institution: str | None = None,
    context: recipes.Context | None = None,
    own: Sequence[tuple[str, str]] = (),
) -> Unlock:
    """The read phase for one statement: its formats in try order, built from its facts."""
    stored = await stored_formats(db, issuer, kind) if issuer else []
    formats, issuer_ids = order_formats(
        issuer_seed=issuer_seed, stored=stored, fallback_seed=fallback_seed, remembered=remembered
    )
    allowed = bool(session is not None and await session.due(db, issuer, kind))
    return Unlock(
        kind=kind,
        issuer=issuer,
        formats=formats,
        issuer_ids=issuer_ids,
        facts=facts_for(private, account_id=account_id, institution=institution),
        context=context or recipes.Context(),
        account_id=account_id,
        cas_scope=cas_scope,
        institution=institution,
        own=list(own),
        research_allowed=allowed,
        session=session,
    )


async def sync_bell(db: AsyncSession, user_id: str) -> None:
    """Mirror what locked statements wait on into the bell; a bell failure never costs
    the import (``statement_bell.sync_statement_password_bell``)."""
    from app.domains.finance import statement_bell  # lazy: it builds on the capture modules

    try:
        async with db.begin_nested():
            await statement_bell.sync_statement_password_bell(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance statement bell sync failed user=%s", user_id)


__all__ = [
    "CAS_ISSUERS",
    "DEFAULT",
    "OWN_PASSWORD_LABEL",
    "RESEARCH_COOLDOWN",
    "Format",
    "ResearchSession",
    "Unlock",
    "audit",
    "default_researcher",
    "facts_for",
    "order_formats",
    "own_password",
    "prepare",
    "research_due",
    "resolve_researcher",
    "stored_formats",
    "sync_bell",
    "upsert_format",
]
