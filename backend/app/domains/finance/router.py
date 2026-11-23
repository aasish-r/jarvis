"""HTTP surface for Money, mounted at ``/api/finance``.

Every read and write is owner-scoped through ``get_current_user``; writes
declare the ``finance`` effect in the service and commit here. The Assistant
uses the same service functions through Capabilities, so REST and the
Conversation can never answer a money question differently.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as clock_today
from app.domains.finance import holdings, loans, service, statement_bell, unlock_answers, wallets
from app.domains.finance.capture import card_statements, cas_import, statement_identity
from app.domains.finance.capture.unlock_contract import (
    UnlockFactRequest,
    UnlockFactResponse,
    UnlockPasswordRequest,
    UnlockPasswordResponse,
)
from app.domains.finance.schemas import (
    CAS_PASSWORD_MAX,
    AccountCreate,
    AccountResponse,
    AccountUpdate,
    ApplyRuleRequest,
    ApplyRuleResponse,
    BillCreate,
    BillResponse,
    BillUpdate,
    CasPasswordUpdate,
    CasState,
    EvidenceResponse,
    HeadCreate,
    HeadResponse,
    HeadUpdate,
    HoldingsResponse,
    LoansResponse,
    MonthResponse,
    OverviewResponse,
    PayeeRuleCreate,
    PayeeRuleResponse,
    PayeeRuleUpdate,
    SettingsResponse,
    SettingsUpdate,
    StatementIdentityState,
    StatementIdentityUpdate,
    StatementPasswordUpdate,
    StatementQuestion,
    StatementState,
    SuggestedBill,
    TaskBudgetPut,
    TaskBudgetResponse,
    TransactionCreate,
    TransactionListResponse,
    TransactionResponse,
    TransactionStatus,
    TransactionUpdate,
    TrendsResponse,
    ValueLinkResponse,
    ValueLinkSet,
    WalletsResponse,
    serialize_account,
    serialize_head,
    serialize_payee_rule,
    serialize_settings,
)
from app.domains.memory import private as private_facts

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/finance", tags=["finance"])

_MONTH_PATTERN = r"^\d{4}-\d{2}$"


def _bad_request(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


# --- Available ----------------------------------------------------------------


@router.get("/overview", response_model=OverviewResponse)
async def overview_route(
    as_of: date | None = Query(
        default=None,
        description="Test/preview override for the user-local 'today'. Omit in normal use.",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_overview(db, current_user.id, as_of=as_of)


# --- Accounts -----------------------------------------------------------------


@router.get("/accounts", response_model=list[AccountResponse])
async def list_accounts_route(
    include_archived: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    accounts = await service.list_accounts(db, current_user.id, include_archived=include_archived)
    return await _serialize_accounts(db, current_user.id, accounts)


async def _serialize_accounts(db: AsyncSession, user_id: str, accounts) -> list[AccountResponse]:
    """Accounts as the client sees them: a wallet's balance is its current one
    (``wallets.current_balances``), so a re-typed balance starts from what was shown."""
    balances = await wallets.current_balances(db, user_id, accounts)
    out = []
    for account in accounts:
        item = serialize_account(account)
        if balances.get(account.id) is not None:
            item.balance_minor = balances[account.id]
        out.append(item)
    return out


@router.post("/accounts", response_model=AccountResponse)
async def create_account_route(
    req: AccountCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await service.create_account(db, current_user.id, req.model_dump(exclude_unset=True))
    await db.commit()
    return (await _serialize_accounts(db, current_user.id, [account]))[0]


@router.patch("/accounts/{account_id}", response_model=AccountResponse)
async def update_account_route(
    account_id: str,
    req: AccountUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await service.get_account(db, current_user.id, account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    try:
        updated = await service.update_account(
            db, current_user.id, account, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return (await _serialize_accounts(db, current_user.id, [updated]))[0]


# --- Heads --------------------------------------------------------------------


@router.get("/heads", response_model=list[HeadResponse])
async def list_heads_route(
    include_archived: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    heads = await service.list_heads(db, current_user.id, include_archived=include_archived)
    # The lazily seeded default Heads are idempotent (stable ids, upsert), so a
    # read returns them without opening the write transaction a GET must not own;
    # the first real write persists them in its own transaction.
    return [serialize_head(head) for head in heads]


@router.post("/heads", response_model=HeadResponse)
async def create_head_route(
    req: HeadCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        head = await service.create_head(db, current_user.id, req.name, sort_order=req.sort_order)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return serialize_head(head)


@router.patch("/heads/{head_id}", response_model=HeadResponse)
async def update_head_route(
    head_id: str,
    req: HeadUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    head = await service.get_head(db, current_user.id, head_id)
    if head is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Head not found")
    try:
        updated = await service.update_head(
            db, current_user.id, head, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return serialize_head(updated)


# --- Transactions -------------------------------------------------------------


@router.get("/transactions", response_model=TransactionListResponse)
async def list_transactions_route(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    month: str | None = Query(
        default=None,
        pattern=_MONTH_PATTERN,
        description="YYYY-MM; sugar for date_from/date_to (an explicit bound wins).",
    ),
    head_id: str | None = Query(default=None, description="A Head id, or 'none' for no Head."),
    account_id: str | None = Query(default=None),
    one_off: bool | None = Query(default=None),
    direction: str | None = Query(
        default=None, description="One type or a comma-separated list (expense,refund)."
    ),
    status: TransactionStatus | None = Query(default=None),
    needs_review: bool | None = Query(
        default=None, description="true is an alias of status=needs_review."
    ),
    tag: str | None = Query(default=None, description="Exact tag (normalised)."),
    task_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        directions = service.parse_directions(direction)
        if month is not None:
            month_from, month_to = service.month_bounds(month)
            date_from = date_from or month_from
            date_to = date_to or month_to
    except ValueError as exc:
        raise _bad_request(exc) from exc
    if needs_review:
        status = "needs_review"
    return await service.transaction_list_response(
        db,
        current_user.id,
        date_from=date_from,
        date_to=date_to,
        head_id=head_id,
        account_id=account_id,
        one_off=one_off,
        direction=directions,
        status=status,
        task_id=task_id,
        query=q,
        tag=tag,
        limit=limit,
        offset=offset,
    )


@router.post("/transactions", response_model=TransactionResponse)
async def create_transaction_route(
    req: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        transaction = await service.create_transaction(
            db, current_user.id, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return (await service.serialize_transactions(db, current_user.id, [transaction]))[0]


@router.get("/transactions/{transaction_id}", response_model=TransactionResponse)
async def get_transaction_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    return (await service.serialize_transactions(db, current_user.id, [transaction]))[0]


@router.get("/transactions/{transaction_id}/evidence", response_model=list[EvidenceResponse])
async def transaction_evidence_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    return await service.transaction_evidence(db, current_user.id, transaction)


@router.get("/transactions/{transaction_id}/value-link", response_model=ValueLinkResponse | None)
async def get_value_link_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The Bill this Expense saved or earned with, or null (#520)."""
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    return await service.get_transaction_value_link(db, current_user.id, transaction)


@router.put("/transactions/{transaction_id}/value-link", response_model=ValueLinkResponse)
async def put_value_link_route(
    transaction_id: str,
    req: ValueLinkSet,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    bill = await service.get_bill(db, current_user.id, req.bill_id)
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found")
    try:
        link = await service.set_transaction_value_link(
            db,
            current_user.id,
            transaction,
            bill=bill,
            kind=req.kind,
            amount_minor=req.amount_minor,
            note=req.note,
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return link


@router.delete("/transactions/{transaction_id}/value-link", status_code=status.HTTP_204_NO_CONTENT)
async def delete_value_link_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    await service.clear_transaction_value_link(db, current_user.id, transaction)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/transactions/{transaction_id}", response_model=TransactionResponse)
async def update_transaction_route(
    transaction_id: str,
    req: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    try:
        updated = await service.update_transaction(
            db, current_user.id, transaction, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return (await service.serialize_transactions(db, current_user.id, [updated]))[0]


@router.post("/transactions/{transaction_id}/rule", response_model=ApplyRuleResponse)
async def apply_rule_route(
    transaction_id: str,
    req: ApplyRuleRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """ "Always for this payee": teach a rule from this row and re-apply it to history."""
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    try:
        rule, applied, token = await service.apply_rule_from_transaction(
            db,
            current_user.id,
            transaction,
            fields=req.fields if req else None,
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return ApplyRuleResponse(
        rule=serialize_payee_rule(rule), applied_count=applied, undo_token=token
    )


@router.delete("/transactions/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_transaction_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(db, current_user.id, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    await service.soft_delete_transaction(db, transaction)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/transactions/{transaction_id}/restore", response_model=TransactionResponse)
async def restore_transaction_route(
    transaction_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    transaction = await service.get_transaction(
        db, current_user.id, transaction_id, include_deleted=True
    )
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    restored = await service.restore_transaction(db, transaction)
    await db.commit()
    return (await service.serialize_transactions(db, current_user.id, [restored]))[0]


# --- Month cash flow ----------------------------------------------------------


@router.get("/month", response_model=MonthResponse)
async def month_route(
    month: str | None = Query(
        default=None,
        pattern=_MONTH_PATTERN,
        description="YYYY-MM; defaults to the owner-local current month.",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await service.month_cash_flow(db, current_user.id, month=month)
    except ValueError as exc:
        raise _bad_request(exc) from exc


# --- Payee rules --------------------------------------------------------------


@router.get("/rules", response_model=list[PayeeRuleResponse])
async def list_rules_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rules = await service.list_payee_rules(db, current_user.id)
    return [serialize_payee_rule(rule) for rule in rules]


@router.post("/rules", response_model=PayeeRuleResponse)
async def create_rule_route(
    req: PayeeRuleCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        rule = await service.create_payee_rule(db, current_user.id, req.model_dump())
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return serialize_payee_rule(rule)


@router.patch("/rules/{rule_id}", response_model=PayeeRuleResponse)
async def update_rule_route(
    rule_id: str,
    req: PayeeRuleUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rule = await service.get_payee_rule(db, current_user.id, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    try:
        updated = await service.update_payee_rule(
            db, current_user.id, rule, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return serialize_payee_rule(updated)


@router.post("/rules/undo/{undo_token}", status_code=status.HTTP_204_NO_CONTENT)
async def undo_rule_route(
    undo_token: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Undo one "always for this payee": restores its rows and rule, once."""
    restored = await service.undo_rule_application(db, current_user.id, undo_token)
    await db.commit()
    if not restored:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nothing to undo")


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule_route(
    rule_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rule = await service.get_payee_rule(db, current_user.id, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    await service.delete_payee_rule(db, rule)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Trends -------------------------------------------------------------------


@router.get("/trends", response_model=TrendsResponse)
async def trends_route(
    months: int = Query(default=6, ge=1, le=24),
    head_id: str | None = Query(default=None, description="A Head id, or 'none' for no Head."),
    account_id: str | None = Query(default=None),
    one_off: bool | None = Query(default=None),
    direction: str | None = Query(
        default=None, description="One type or a comma-separated list (expense,refund)."
    ),
    tag: str | None = Query(default=None, description="Exact tag (normalised)."),
    q: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Monthly spending over the feed's filter: the chart is the list over time."""
    try:
        directions = service.parse_directions(direction)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    return await service.trends(
        db,
        current_user.id,
        months=months,
        head_id=head_id,
        account_id=account_id,
        one_off=one_off,
        direction=directions,
        tag=tag,
        query=q,
    )


# --- Settings -----------------------------------------------------------------


@router.get("/settings", response_model=SettingsResponse)
async def get_settings_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await service.get_settings(db, current_user.id)
    return serialize_settings(
        settings,
        await cas_import.cas_state(db, current_user.id),
        await service.inferred_home_city(db, current_user.id),
        await _statement_state(db, current_user.id),
    )


@router.put("/settings", response_model=SettingsResponse)
async def update_settings_route(
    req: SettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await service.update_settings(
        db, current_user.id, req.model_dump(exclude_unset=True, exclude_none=True)
    )
    await db.commit()
    return serialize_settings(
        settings,
        await cas_import.cas_state(db, current_user.id),
        await service.inferred_home_city(db, current_user.id),
        await _statement_state(db, current_user.id),
    )


@router.put("/cas-password", response_model=CasState)
async def put_cas_password_route(
    req: CasPasswordUpdate,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Store (or clear, with null/"") one scope's CAS PDF password. Write-only (#359).

    ``scope`` is ``depository`` (NSDL/CDSL, usually the PAN) or ``rta``
    (CAMS/KFintech). The response says only whether each password is set.
    Saving one re-queues the statements that were waiting for a password and
    starts an import right away.
    """
    if req.password is not None and len(req.password) > CAS_PASSWORD_MAX:
        # Never echo the value back (a validation error would).
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password is too long.")
    password_set = await cas_import.set_password(db, current_user.id, req.scope, req.password)
    await db.commit()
    if password_set:
        background.add_task(cas_import.run_user_import, current_user.id)
    return await cas_import.cas_state(db, current_user.id)


async def _statement_state(db: AsyncSession, user_id: str) -> StatementState:
    """Which Statement identity fields are set, and the cards waiting on a password.

    Never a value: not an identity field, not a password, not a pattern id."""
    identity = await statement_identity.identity_state(db, user_id)
    return StatementState(
        identity=StatementIdentityState(**identity.__dict__),
        questions=[
            StatementQuestion(
                account_id=question.account_id,
                account_name=question.account_name,
                issuer=question.issuer,
                status=question.status,
                statement_date=question.statement_date,
            )
            for question in await card_statements.questions(db, user_id)
        ],
    )


@router.put("/statement-identity", response_model=StatementState)
async def put_statement_identity_route(
    req: StatementIdentityUpdate,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Set (or, per field with null/"", clear) the Statement identity. Write-only (#528).

    First name, last name, date of birth (``YYYY-MM-DD``), PAN and optionally each
    card's last four digits, encrypted at rest. The response says only which are set;
    a refusal names the field, never the value. Saving retries the statements that
    were waiting on a password and starts an import right away.
    """
    submitted = {name: getattr(req, name) for name in req.model_fields_set}
    try:
        await statement_identity.set_identity(db, current_user.id, submitted)
    except statement_identity.InvalidIdentity as exc:
        await db.rollback()
        raise _bad_request(exc) from None
    await statement_bell.sync_statement_password_bell(db, current_user.id)
    await db.commit()
    background.add_task(card_statements.run_user_import, current_user.id)
    return await _statement_state(db, current_user.id)


@router.put("/statement-password", response_model=StatementState)
async def put_statement_password_route(
    req: StatementPasswordUpdate,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Store (or clear, with null/"") one card's or loan's own statement password. Write-only.

    The answer to the quiet Money question when no known pattern opens its
    statement (#528, #541). Saving it retries that account's statements, and only those.
    """
    try:
        stored = await statement_identity.set_statement_password(
            db, current_user.id, req.account_id, req.password
        )
    except statement_identity.InvalidIdentity as exc:
        await db.rollback()
        raise _bad_request(exc) from None
    if stored is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    await statement_bell.sync_statement_password_bell(db, current_user.id)
    await db.commit()
    if stored:
        background.add_task(card_statements.run_user_import, current_user.id)
    return await _statement_state(db, current_user.id)


# --- Statement unlock answers (#543) ------------------------------------------


def _parse_secret_body(model, body: Any):
    """Validate a body that carries a value or a password, refusing without echoing it.

    FastAPI's own 422 lists each error's ``input`` (the whole body for a model-level
    check), which would send the secret back; this keeps the location and message only.
    """
    try:
        return model.model_validate(body)
    except ValidationError as exc:
        errors = exc.errors(include_url=False, include_context=False, include_input=False)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in errors],
        ) from None


@router.post("/unlock/fact", response_model=UnlockFactResponse)
async def unlock_fact_route(
    body: Any = Body(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UnlockFactResponse:
    """Answer a ``statement_unlock`` fact item: save the private fact, retry now.

    Saves the fact privately, requeues every statement waiting on it and runs the
    capture pass straight away. The response counts what opened and what still
    waits; it never echoes the value, and a refusal names the field only.
    Body: ``UnlockFactRequest`` (``{field, scope?, value}``).
    """
    req = _parse_secret_body(UnlockFactRequest, body)
    try:
        return await unlock_answers.answer_fact(db, current_user.id, req)
    except private_facts.InvalidPrivateFact as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


@router.post("/unlock/password", response_model=UnlockPasswordResponse)
async def unlock_password_route(
    body: Any = Body(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UnlockPasswordResponse:
    """Answer a ``statement_unlock`` password item: learn from it or keep it, retry now.

    A password a recipe rebuilds teaches that format for the issuer and is not kept;
    one a tried format almost rebuilds corrects that fact (``corrected_fact``, undone
    through the memory restore path); any other is kept privately for that account
    or CAS scope. The response never echoes the password.
    Body: ``UnlockPasswordRequest`` (``{account_id | cas_scope, password}``).
    """
    req = _parse_secret_body(UnlockPasswordRequest, body)
    try:
        return await unlock_answers.answer_password(db, current_user.id, req)
    except unlock_answers.AccountNotFound:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Account not found."
        ) from None
    except private_facts.InvalidPrivateFact as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None


# --- Holdings -----------------------------------------------------------------


@router.get("/loans", response_model=LoansResponse)
async def loans_route(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> LoansResponse:
    return await loans.loans_response(db, current_user.id)


@router.get("/wallets", response_model=WalletsResponse)
async def wallets_route(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WalletsResponse:
    """Every live wallet with its balance (``None`` until set) and this month's spend."""
    return await wallets.wallets_response(db, current_user.id)


@router.get("/holdings", response_model=HoldingsResponse)
async def holdings_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """What the owner holds per the latest CAS statements (no live prices)."""
    return await holdings.holdings_response(db, current_user.id)


# --- Bills --------------------------------------------------------------------


@router.get("/bills", response_model=list[BillResponse])
async def list_bills_route(
    include_inactive: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.list_bill_responses(db, current_user.id, include_inactive=include_inactive)


@router.post("/bills", response_model=BillResponse)
async def create_bill_route(
    req: BillCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        bill = await service.create_bill(db, current_user.id, req.model_dump())
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    day = await clock_today(db, current_user.id)
    return await service.bill_response(db, current_user.id, bill, day)


@router.get("/bills/suggestions", response_model=list[SuggestedBill])
async def suggested_bills_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Payees the recurring detector finds that no Bill tracks yet (#519)."""
    return await service.suggested_bills(db, current_user.id)


@router.put("/bills/suggestions/{payee_key}/dismissal", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_suggested_bill_route(
    payee_key: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """ "Not a bill": the detector never suggests this payee again (#533)."""
    await service.dismiss_suggested_bill(db, current_user.id, payee_key)
    await db.commit()


@router.delete("/bills/suggestions/{payee_key}/dismissal", status_code=status.HTTP_204_NO_CONTENT)
async def undismiss_suggested_bill_route(
    payee_key: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Undo a "Not a bill" so the payee may be suggested again (#533)."""
    await service.undismiss_suggested_bill(db, current_user.id, payee_key)
    await db.commit()


@router.patch("/bills/{bill_id}", response_model=BillResponse)
async def update_bill_route(
    bill_id: str,
    req: BillUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    bill = await service.get_bill(db, current_user.id, bill_id)
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found")
    try:
        updated = await service.update_bill(
            db, current_user.id, bill, req.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    day = await clock_today(db, current_user.id)
    return await service.bill_response(db, current_user.id, updated, day)


@router.delete("/bills/{bill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_bill_route(
    bill_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    bill = await service.get_bill(db, current_user.id, bill_id)
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found")
    await service.delete_bill(db, bill)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Task budgets -------------------------------------------------------------


@router.get("/tasks/{task_id}/budget", response_model=TaskBudgetResponse)
async def get_task_budget_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await service.resolve_task(db, current_user.id, task_id=task_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return await service.task_budget_response(db, current_user.id, task_id)


@router.put("/tasks/{task_id}/budget", response_model=TaskBudgetResponse)
async def put_task_budget_route(
    task_id: str,
    req: TaskBudgetPut,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        task = await service.resolve_task(db, current_user.id, task_id=task_id)
        if (
            req.planned_head_id
            and await service.get_head(db, current_user.id, req.planned_head_id) is None
        ):
            raise ValueError(f"Head '{req.planned_head_id}' was not found.")
        result = await service.set_task_budget(
            db,
            current_user.id,
            task=task,
            planned_minor=req.planned_minor,
            planned_head_id=req.planned_head_id,
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    await db.commit()
    return result
