"""The two answers to a ``statement_unlock`` bell item (#543).

- :func:`answer_fact` (``POST /api/finance/unlock/fact``) saves one missing private
  fact through ``memory.private.set_private``, requeues every statement waiting on
  it (or whose tried formats used it, AC14) and runs the capture pass straight away
  (AC7). An item that is still waiting after the pass says so.
- :func:`answer_password` (``POST /api/finance/unlock/password``) works backwards
  from the typed password with ``recipes.match_password`` against the formats tried:

  - ``Learned``: the recipe is stored as a ``learned``, ``verified`` format for the
    issuer and the password is not kept (AC9, AC16);
  - ``NearMiss``: that private fact is replaced and named back as
    ``corrected_fact``, whose ``memory_id`` (the replaced row) the client restores
    for Undo; the format is kept (AC15);
  - neither: the password is stored as the account's (or CAS scope's) private
    ``statement_password`` (AC9).

  In every case the account's statements are requeued and the pass runs.

- :func:`reveal_tried` (``POST /api/finance/unlock/reveal``, #547) shows the owner
  the password one tried format builds now, through the same target, facts and
  recipe the password answer matches against. Nothing is stored or requeued.

Hard rule: no fact value or password is logged, returned, put in an exception or
handed to a model. A refusal names the field only.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import statement_bell
from app.domains.finance.capture import card_statements, recipes, statement_patterns, trust, unlock
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceCasStatement,
    FinanceLoanReport,
    FinanceSourceRecord,
    StatementFormat,
)
from app.domains.finance.capture.unlock_contract import (
    CorrectedFact,
    LearnedFormat,
    TriedRevealRequest,
    TriedRevealResponse,
    UnlockFactRequest,
    UnlockFactResponse,
    UnlockPasswordRequest,
    UnlockPasswordResponse,
    WaitingOnFact,
    WaitingOnPassword,
    fact_key,
)
from app.domains.finance.models import FinanceAccount
from app.domains.memory import private

logger = logging.getLogger(__name__)

PASSWORD_ACCOUNT_KINDS = ("credit_card", "loan")
OPENED_STATUSES = ("ok", "duplicate", "superseded", "suspect")
_REQUEUE_STATUSES = (*statement_bell.LOCKED_STATUSES, "unreadable")
_MODELS = {
    "card": FinanceCardStatement,
    "loan": FinanceLoanReport,
    "cas": FinanceCasStatement,
}


class AccountNotFound(LookupError):  # noqa: N818 - a refusal, not a failure
    """The answer names an account that is not the owner's card or loan."""


class FormatNotFound(LookupError):  # noqa: N818 - a refusal, not a failure
    """The reveal names a format that is not among the target's tried formats."""


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- The capture pass -------------------------------------------------------------


INLINE_CARD_READS = 2


async def run_pass(
    db: AsyncSession,
    user_id: str,
    kinds: frozenset[str],
    card_ids: Collection[str] | None = None,
) -> bool:
    """Run the capture pass of each statement kind that was requeued; never raises.

    Runs inside the request, so no web research (``researcher=None``). The card pass
    reads each opened statement with the model, so inline it reads only the requeued
    statements of this answer (``card_ids``), at most :data:`INLINE_CARD_READS`; the
    rest stay ``pending`` for the background pass. Loan and CAS passes run as usual.
    ``True`` when every pass ran; ``False`` when one was busy (a background pass for
    this owner was in flight) or failed, so its statements may not have been read.
    """
    from app.domains.finance.capture import card_statements, cas_import, loan_report

    async def card(db: AsyncSession, user_id: str, **kwargs):
        if card_ids is not None:
            kwargs.update(only=frozenset(card_ids), limit=INLINE_CARD_READS)
        return await card_statements.process_statements(db, user_id, **kwargs)

    passes = {
        "card": card,
        "loan": loan_report.process_statements,
        "cas": cas_import.process_statements,
    }
    settled = True
    for kind in ("card", "loan", "cas"):
        if kind not in kinds:
            continue
        try:
            report = await passes[kind](db, user_id, researcher=None)
        except Exception as exc:  # noqa: BLE001 - an answer is saved even if the pass fails
            await db.rollback()
            logger.warning(
                "finance unlock pass failed user=%s kind=%s error=%s",
                user_id,
                kind,
                type(exc).__name__,
            )
            settled = False
            continue
        if getattr(report, "status", None) == "busy":
            settled = False
    return settled


@dataclass(frozen=True)
class _Requeued:
    ids: dict[str, list[str]]  # kind -> statement ids

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset(kind for kind, ids in self.ids.items() if ids)


async def _requeue(db: AsyncSession, user_id: str, ids: dict[str, list[str]]) -> _Requeued:
    for kind, statement_ids in ids.items():
        if not statement_ids:
            continue
        model = _MODELS[kind]
        await db.execute(
            update(model)
            .where(model.user_id == user_id, model.id.in_(statement_ids))
            .values(status="pending", attempts=0, note=None)
        )
    await db.flush()
    write_effect(EffectResource.finance)
    return _Requeued(ids)


@dataclass(frozen=True)
class _Outcome:
    opened: int
    still_waiting: int  # locked again, or not read yet
    unread: int  # still ``pending``: the pass did not reach them
    settled: bool  # every pass ran (none was busy or failed)

    @property
    def all_read(self) -> bool:
        return self.settled and self.unread == 0


async def _outcome(db: AsyncSession, user_id: str, requeued: _Requeued, settled: bool) -> _Outcome:
    """What became of the requeued statements after the pass."""
    opened = waiting = unread = 0
    for kind, statement_ids in requeued.ids.items():
        if not statement_ids:
            continue
        model = _MODELS[kind]
        statuses = (
            await db.execute(
                select(model.status).where(model.user_id == user_id, model.id.in_(statement_ids))
            )
        ).scalars()
        for status in statuses:
            if status in OPENED_STATUSES:
                opened += 1
            elif status in (*statement_bell.LOCKED_STATUSES, "pending"):
                waiting += 1
                if status == "pending":
                    unread += 1
    return _Outcome(opened=opened, still_waiting=waiting, unread=unread, settled=settled)


async def _resume(db: AsyncSession, user_id: str, requeued: _Requeued) -> _Outcome:
    """Commit the answer, run the pass on what it requeued, then reconcile the bell."""
    await statement_bell.sync_statement_password_bell(db, user_id)
    await db.commit()
    settled = True
    if requeued.kinds:
        settled = (
            await run_pass(db, user_id, requeued.kinds, card_ids=requeued.ids.get("card"))
            is not False
        )
    await statement_bell.sync_statement_password_bell(db, user_id)
    await db.commit()
    return await _outcome(db, user_id, requeued, settled)


# --- The fact answer ----------------------------------------------------------------


def _uses_field(need: WaitingOnPassword, field_name: str) -> bool:
    return any(field_name in tried.fields_used for tried in need.tried)


async def answer_fact(db: AsyncSession, user_id: str, req: UnlockFactRequest) -> UnlockFactResponse:
    """Save one private fact and retry every statement waiting on it (AC7, AC14).

    Raises :class:`private.InvalidPrivateFact` (naming the field) on a bad value.
    """
    label = None
    if req.scope and req.field in ("card_last4", "customer_id"):
        # The scope's own name ("HDFC Regalia card") labels the stored fact.
        label = await _scope_label(db, user_id, req.field, req.scope)
    await private.set_private(db, user_id, req.field, req.scope, req.value, label=label)
    scope = private.clean_scope(req.field, req.scope)

    ids: dict[str, list[str]] = {kind: [] for kind in _MODELS}
    for waiting in await statement_bell.waiting_statements(db, user_id):
        need = waiting.need
        if isinstance(need, WaitingOnFact):
            retry = need.field == req.field and (need.scope or None) == scope
        else:
            # A fact the tried formats used was fixed (AC14), or the row was locked
            # before #543 and never said what it needs.
            retry = _uses_field(need, req.field) or not need.tried
        if retry and waiting.status != "pending":
            ids[waiting.kind].append(waiting.statement_id)
    requeued = await _requeue(db, user_id, ids)
    outcome = await _resume(db, user_id, requeued)
    # "Still didn't open" only when the pass really read every requeued statement;
    # otherwise the background pass settles the item.
    if requeued.kinds and outcome.all_read and outcome.opened == 0 and outcome.still_waiting:
        await statement_bell.mark_still_locked(db, user_id, fact_key(req.field, scope))
        await db.commit()
    return UnlockFactResponse(opened=outcome.opened, still_waiting=outcome.still_waiting)


async def _scope_label(db: AsyncSession, user_id: str, field_name: str, scope: str) -> str | None:
    if field_name == "card_last4":
        account = await db.get(FinanceAccount, scope)
        if account is not None and account.user_id == user_id:
            return f"{account.name} last 4 digits"
        return None
    return f"{scope} customer ID"


# --- The password answer ---------------------------------------------------------------


@dataclass(frozen=True)
class _Target:
    """What a typed password is for: the account (or CAS scope) and its statements."""

    kind: str  # card | loan | cas
    issuer: str  # the format key capture uses (unlock.prepare's issuer)
    learn_issuers: tuple[str, ...]  # every key a learned format is stored under
    institution: str | None
    account: FinanceAccount | None
    cas_scope: str | None
    context: recipes.Context
    tried: tuple[recipes.Recipe, ...]
    statement_ids: tuple[str, ...]
    label: str  # the non-secret label of a stored password


async def _account(db: AsyncSession, user_id: str, account_id: str) -> FinanceAccount:
    account = (
        await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.user_id == user_id,
                FinanceAccount.id == account_id,
                FinanceAccount.kind.in_(PASSWORD_ACCOUNT_KINDS),
            )
        )
    ).scalar_one_or_none()
    if account is None:
        raise AccountNotFound(account_id)
    return account


async def _recipe(db: AsyncSession, format_id: str) -> recipes.Recipe | None:
    seed = recipes.seed_recipe(format_id)
    if seed is not None:
        return seed
    row = await db.get(StatementFormat, format_id)
    if row is None or not row.recipe:
        return None
    return recipes.Recipe(row.id, tuple(str(token) for token in row.recipe))


async def _issuer_formats(db: AsyncSession, issuer: str, kind: str) -> list[recipes.Recipe]:
    rows = (
        await db.execute(
            select(StatementFormat)
            .where(
                StatementFormat.issuer == issuer,
                StatementFormat.kind == kind,
                StatementFormat.status != "failed",
            )
            .order_by(StatementFormat.created_at, StatementFormat.id)
        )
    ).scalars()
    return [recipes.Recipe(row.id, tuple(str(t) for t in row.recipe)) for row in rows if row.recipe]


async def _tried(
    db: AsyncSession,
    waiting: list[statement_bell.Waiting],
    issuer: str,
    kind: str,
    seed: tuple[recipes.Recipe, ...] = (),
) -> tuple[recipes.Recipe, ...]:
    """The formats tried for these statements; the issuer's known ones when none is named."""
    found: list[recipes.Recipe] = []
    for item in waiting:
        if isinstance(item.need, WaitingOnPassword):
            for tried in item.need.tried:
                recipe = await _recipe(db, tried.format_id)
                if recipe is not None and recipe not in found:
                    found.append(recipe)
    if found:
        return tuple(found)
    found.extend(r for r in seed if r not in found)
    found.extend(r for r in await _issuer_formats(db, issuer, kind) if r not in found)
    return tuple(found)


async def _target(
    db: AsyncSession, user_id: str, *, account_id: str | None, cas_scope: str | None
) -> _Target:
    """The account (or CAS scope) an answer or a reveal is for; exactly one is given."""
    every = await statement_bell.waiting_statements(db, user_id)
    if cas_scope is not None:
        waiting = [w for w in every if w.cas_scope == cas_scope]
        locked = (
            await db.execute(
                select(FinanceCasStatement.id, FinanceCasStatement.cas_kind).where(
                    FinanceCasStatement.user_id == user_id,
                    FinanceCasStatement.status.in_(_REQUEUE_STATUSES),
                )
            )
        ).tuples()
        in_scope = {
            sid for sid, cas_kind in locked if statement_bell.cas_scope_of(cas_kind) == cas_scope
        }
        ids = {w.statement_id for w in waiting} | in_scope
        # Formats are keyed per registrar/depository, exactly as capture keys them.
        kinds = {
            cas_kind
            for sid, cas_kind in (
                await db.execute(
                    select(FinanceCasStatement.id, FinanceCasStatement.cas_kind).where(
                        FinanceCasStatement.user_id == user_id, FinanceCasStatement.id.in_(ids)
                    )
                )
            ).tuples()
        }
        issuers = tuple(sorted({unlock.CAS_ISSUERS.get(k, k) for k in kinds if k}))
        return _Target(
            kind="cas",
            issuer=issuers[0] if issuers else "",
            learn_issuers=issuers,
            institution=None,
            account=None,
            cas_scope=cas_scope,
            context=recipes.Context(),
            tried=await _tried(
                db, waiting, issuers[0] if issuers else "", "cas", recipes.seed_for_issuer("cas")
            ),
            statement_ids=tuple(sorted(ids)),
            label=private.default_label("statement_password", cas_scope),
        )

    account = await _account(db, user_id, account_id or "")
    kind = "loan" if account.kind == "loan" else "card"
    waiting = [w for w in every if w.account_id == account.id and w.kind == kind]
    model = _MODELS[kind]
    newest = (
        await db.execute(
            select(model)
            .where(
                model.user_id == user_id,
                model.account_id == account.id,
            )
            .order_by(model.received_at.desc(), model.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    locked = (
        await db.execute(
            select(model.id).where(
                model.user_id == user_id,
                model.account_id == account.id,
                model.status.in_(_REQUEUE_STATUSES),
            )
        )
    ).scalars()
    ids = {w.statement_id for w in waiting} | set(locked)
    record = (
        await db.get(FinanceSourceRecord, newest.source_record_id) if newest is not None else None
    )
    if kind == "loan":
        # The same key loan capture uses: the DKIM signer, else the report's lender.
        signer = trust.loan_signer(record.dkim_domain) if record is not None else None
        issuer = signer or (newest.lender if newest is not None else (account.institution or ""))
        institution = issuer
        lender = statement_patterns.lender_for_institution(issuer)
        seed = (*recipes.LENDER_SEED.get(lender or "", ()), *recipes.FALLBACK_SEED)
        context = recipes.Context(loan_account=newest.account_ref if newest is not None else None)
    else:
        if newest is not None and record is not None:
            # Exactly the key card capture builds (card_statements.pending_jobs): the
            # DKIM signer's institution, else the statement's own issuer.
            institution = trust.institution_for_domain(record.dkim_domain) or ""
            issuer = card_statements.format_issuer(newest, institution)
        else:
            institution = account.institution or ""
            issuer = institution
        seed_key = statement_patterns.issuer_for_institution(institution) or (
            newest.issuer if newest is not None else ""
        )
        seed = recipes.seed_for_issuer(seed_key or "")
        context = recipes.Context(card_last4=account.last4)
    return _Target(
        kind=kind,
        issuer=issuer,
        learn_issuers=(issuer,) if issuer else (),
        institution=institution or None,
        account=account,
        cas_scope=None,
        context=context,
        tried=await _tried(db, waiting, issuer, kind, tuple(seed)),
        statement_ids=tuple(sorted(ids)),
        label=f"{account.name} statement password",
    )


async def _learn(db: AsyncSession, target: _Target, recipe: recipes.Recipe) -> str:
    """Store the recipe as a verified format under every key capture reads it by."""
    label = recipes.label(recipe)
    now = _utcnow()
    for issuer in target.learn_issuers:
        await unlock.upsert_format(
            db,
            issuer=issuer,
            kind=target.kind,
            tokens=recipe.tokens,
            origin="learned",
            status="verified",
            label=label[:255],
            verified_at=now,
        )
    await db.flush()
    return label


async def _facts(db: AsyncSession, user_id: str, target: _Target) -> recipes.Facts:
    """The same facts capture builds for this target's statements (unlock.facts_for)."""
    return unlock.facts_for(
        await private.private_values(db, user_id),
        account_id=target.account.id if target.account is not None else None,
        institution=target.institution,
    )


def _fact_value(field_name: str, value: object) -> str:
    return value.isoformat() if isinstance(value, date) else str(value)


async def answer_password(
    db: AsyncSession, user_id: str, req: UnlockPasswordRequest
) -> UnlockPasswordResponse:
    """Learn from (or keep) a typed last-resort password, then retry the statements.

    Raises :class:`AccountNotFound` for an account that is not the owner's card or
    loan, and :class:`private.InvalidPrivateFact` (naming the field) on a bad value.
    """
    target = await _target(db, user_id, account_id=req.account_id, cas_scope=req.cas_scope)
    facts = await _facts(db, user_id, target)
    match = recipes.match_password(req.password, facts, target.context, target.tried)
    learned: LearnedFormat | None = None
    corrected: CorrectedFact | None = None
    if isinstance(match, recipes.Learned) and target.learn_issuers:
        learned = LearnedFormat(label=await _learn(db, target, match.recipe))
    elif isinstance(match, recipes.NearMiss) and match.field in private.UNSCOPED_FIELDS:
        write = await private.set_private(
            db, user_id, match.field, None, _fact_value(match.field, match.corrected_value)
        )
        corrected = CorrectedFact(
            memory_id=write.replaced_id or write.memory_id,
            field=match.field,  # type: ignore[arg-type]
            label=write.label,
        )
    else:
        await private.set_private(
            db,
            user_id,
            "statement_password",
            target.cas_scope or (target.account.id if target.account else None),
            req.password,
            label=target.label,
        )
    del facts, match
    requeued = await _requeue(db, user_id, {target.kind: list(target.statement_ids)})
    outcome = await _resume(db, user_id, requeued)
    return UnlockPasswordResponse(
        opened=outcome.opened, learned_format=learned, corrected_fact=corrected
    )


# --- The tried-format reveal (#547) ----------------------------------------------------


async def reveal_tried(
    db: AsyncSession, user_id: str, req: TriedRevealRequest
) -> TriedRevealResponse:
    """The one password a tried format builds now from the owner's current facts (#547).

    Built through exactly the target, facts and recipe :func:`answer_password`
    matches against, so the value is what capture tries. Read-only: nothing is
    stored, requeued or logged but the user, the target and the format id.

    Raises :class:`AccountNotFound` for an account that is not the owner's card or
    loan, and :class:`FormatNotFound` for a format that is not among the target's
    tried formats. A format whose facts are missing answers ``value=None`` and the
    absent fields.
    """
    target = await _target(db, user_id, account_id=req.account_id, cas_scope=req.cas_scope)
    recipe = next((r for r in target.tried if r.id == req.format_id), None)
    if recipe is None:
        raise FormatNotFound(req.format_id)
    if not all(name in recipes.TOKENS for name in recipe.tokens):
        # A researched format can name a token Jarvis cannot build (match_password
        # skips these too): nothing to show, and no fact is missing.
        return TriedRevealResponse(value=None, missing=[])
    facts = await _facts(db, user_id, target)
    built = recipes.build_all(recipe, facts, target.context)
    del facts
    logger.info(
        "finance unlock reveal user=%s target=%s format=%s",
        user_id,
        target.cas_scope or (target.account.id if target.account is not None else ""),
        recipe.id,
    )
    if isinstance(built, recipes.Missing):
        return TriedRevealResponse(value=None, missing=list(built.fields))  # type: ignore[arg-type]
    response = TriedRevealResponse(value=built[0])
    del built
    return response


__all__ = [
    "OPENED_STATUSES",
    "AccountNotFound",
    "FormatNotFound",
    "answer_fact",
    "answer_password",
    "reveal_tried",
    "run_pass",
]
