"""Owner-run tooling over stored email evidence (#354). Prints aggregates only.

Run inside the app container (it uses the app's database and model settings)::

    python -m app.domains.finance.capture.tools reparse --user-email you@example.com --dry-run
    python -m app.domains.finance.capture.tools reparse --user-email you@example.com
    python -m app.domains.finance.capture.tools export-fixtures \\
        --user-email you@example.com --out /data/finance-fixtures.json --limit 200

``reparse`` re-runs pre-triage, extraction + verification over the stored Gmail
evidence. Triage settles what code already understands with no model call; the
stats show ``triaged_out`` (by reason) beside ``llm_calls`` (the emails that
would reach the model).
With ``--dry-run`` nothing is written: it prints counts by kind, actions,
reasons (including ``amount_unanchored``, ``amount_ambiguous`` and
``new_account`` — a row that would wait for "Is <bank> ••1234 yours?"), proven
vs unproven amounts, trusted vs untrusted senders, would-post / would-stage, and
bank-looking senders whose mail has no DKIM domain (the spoofing signal, or a
bank that does not sign). Without
``--dry-run`` it refreshes each record's stored reading; a record that never
booked is booked now if it passes, and a record that already has a candidate is
never booked again. ``--limit`` caps the number of emails read (newest first) —
every email is one extraction-model call.

``fastag-repair`` (#565) fixes the FASTag tolls booked before prompt v3: tolls the
old readers or the model's ``transaction_type`` put on a bank account, or booked
as a wallet transfer. Run it once, dry run first::

    python -m app.domains.finance.capture.tools fastag-repair --user-email you@example.com --dry-run
    python -m app.domains.finance.capture.tools fastag-repair --user-email you@example.com

It selects captured, live, never-edited rows whose source email's subject says
FASTag and that sit on a non-wallet account or are an unpaired wallet transfer
(one model call each; never the amount, never a new row). The current prompt
re-reads the email; a row the new reading calls a toll is re-booked in place (the
FASTag wallet, expense, Head Travel, tags ``car``/``toll``, "Toll at <plaza>", the
toll key), every other row is left alone and counted. A row that is paired with
another leg, or still waiting on a question, is left alone and counted. It commits
before each model call, each row has its own savepoint, and a second run finds only
the rows that are still not tolls. ``--dry-run`` makes the model calls and writes
nothing; it prints would-fix / not-a-toll / failed counts and the account kinds
moved (``bank -> wallet``).

``export-fixtures`` writes up to ``--limit`` stored emails as ANONYMISED test
fixtures (``anonymize.Anonymizer``): account digits, names, phone numbers, VPAs,
personal email addresses and reference ids become consistent fakes; amounts,
merchant names, dates and layout stay. The stored extraction rides along so it
can become the recorded model answer. Copy the file out of the container and
review it before committing it as corpus.

``cas-check`` and ``cas-requeue`` (#359) live in ``cas_tools``: a read-only,
counts-only check of the CAS holdings import against the owner's real
statements, and a reset that lets a parser fix re-apply.

No command prints a body, a name or an account number.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from email.utils import parseaddr
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.models import User
from app.domains.finance import places
from app.domains.finance.capture import (
    accounts,
    cas_tools,
    fastag,
    own_money,
    pipeline,
    processor,
    requeue,
    verify,
)
from app.domains.finance.capture.anonymize import Anonymizer, leaks
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.extraction import extract_email
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.capture.trust import sender_class
from app.domains.finance.models import FinanceAccount, FinanceTransaction

GMAIL = "gmail"


async def find_user(db: AsyncSession, email: str) -> User:
    result = await db.execute(select(User).where(User.email == email.strip().lower()))
    user = result.scalar_one_or_none()
    if user is None:
        result = await db.execute(select(User).where(User.email == email.strip()))
        user = result.scalar_one_or_none()
    if user is None:
        raise SystemExit(f"No user with email {email!r}.")
    return user


async def _records(db: AsyncSession, user_id: str, limit: int) -> list[FinanceSourceRecord]:
    statement = (
        select(FinanceSourceRecord)
        .where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == GMAIL,
            FinanceSourceRecord.raw_body_encrypted.is_not(None),
        )
        .order_by(FinanceSourceRecord.received_at.desc(), FinanceSourceRecord.created_at.desc())
    )
    if limit > 0:
        statement = statement.limit(limit)
    return list((await db.execute(statement)).scalars().all())


def _from_domain(sender: str | None) -> str:
    return parseaddr(sender or "")[1].rpartition("@")[2].lower()


async def _account_unconfirmed(
    db: AsyncSession, user_id: str, assessment: verify.Assessment
) -> bool:
    """Would this row wait for "Is <bank> ••1234 yours?" (read-only check)."""
    if not (assessment.account_last4 and assessment.account_kind and assessment.institution):
        return False
    account, archived = await accounts.find_account(
        db,
        user_id,
        institution=assessment.institution,
        last4=assessment.account_last4,
        kind=assessment.account_kind,
    )
    if assessment.account_owned:
        return False  # confirmed by the alert itself, no question
    return not archived and (account is None or account.discovered)


def _is_money_kind(kind: str) -> bool:
    return kind in ("bank_alert", "card_alert", "upi_alert", "investment_confirmation", "promo")


async def reparse(
    db: AsyncSession,
    user_id: str,
    *,
    dry_run: bool,
    limit: int = 0,
    llm: LLMClient | None = None,
) -> dict:
    """Re-read stored evidence; returns aggregate stats (never bodies or names)."""
    records = await _records(db, user_id, limit)
    context = await processor.owner_context(db, user_id, seed=not dry_run)
    pending = []
    stats: dict = {
        "emails": len(records),
        "dry_run": dry_run,
        "by_kind": Counter(),
        "actions": Counter(),
        "reasons": Counter(),
        "amount": Counter(),
        "sender": Counter(),
        "bank_from_without_dkim": 0,
        "bank_from_with_foreign_dkim": 0,
        "failed": 0,
        "outcomes": Counter(),
        "would_post": 0,
        "would_stage": 0,
        "triaged_out": Counter(),
        "llm_calls": 0,
    }
    for record in records:
        try:
            body = decrypt_body(record.raw_body_encrypted)
        except Exception:  # noqa: BLE001
            stats["failed"] += 1
            continue
        if sender_class(_from_domain(record.sender)) == "bank":
            if record.dkim_domain is None:
                stats["bank_from_without_dkim"] += 1
            elif sender_class(record.dkim_domain) != "bank":
                stats["bank_from_with_foreign_dkim"] += 1
        settled = processor.triage_record(record, body)
        if settled is not None:
            # Code settles it: zero model calls.
            stats["triaged_out"][settled.reason] += 1
            stats["by_kind"][settled.kind] += 1
            if not dry_run and await pipeline.candidate_for_source(db, user_id, record.id) is None:
                await processor.apply_triage(db, user_id, record, settled)
                stats["outcomes"]["triaged"] += 1
            continue
        pending.append((record.id, record.sender, record.subject, record.received_at, body))
    stats["llm_calls"] = len(pending)
    await db.commit()  # never hold a write transaction across the model calls

    if pending:
        llm = llm or get_llm_client(settings.extraction_model)
    model = processor.model_name(llm) if llm is not None else ""
    for record_id, sender, subject, received_at, body in pending:
        try:
            extraction = await extract_email(
                llm,
                sender=sender,
                subject=subject,
                received_at=received_at,
                body=body,
                heads=context.head_names,
                rules=context.rules,
                sender_class=sender_class(
                    (await db.get(FinanceSourceRecord, record_id)).dkim_domain
                ),
            )
        except Exception:  # noqa: BLE001
            stats["failed"] += 1
            continue
        record = await db.get(FinanceSourceRecord, record_id)
        assessment = verify.assess(
            extraction,
            body=body,
            dkim_domain=record.dkim_domain,
            received_at=received_at,
            subject=record.subject,
        )
        stats["by_kind"][extraction.kind] += 1
        stats["actions"][assessment.action] += 1
        reasons = list(assessment.reasons)
        if assessment.action in (verify.BOOK, verify.STAGE) and await _account_unconfirmed(
            db, user_id, assessment
        ):
            reasons.append(verify.NEW_ACCOUNT)
        for reason in reasons:
            stats["reasons"][reason] += 1
        if assessment.action == verify.BOOK and not reasons:
            stats["would_post"] += 1
        elif assessment.action in (verify.BOOK, verify.STAGE):
            stats["would_stage"] += 1
        if _is_money_kind(extraction.kind) and extraction.amount:
            stats["amount"]["verified" if assessment.amount_verified else "unverified"] += 1
        if _is_money_kind(extraction.kind):
            stats["sender"]["trusted" if assessment.sender_trusted else "untrusted"] += 1
        if dry_run:
            continue
        try:
            has_candidate = (
                await pipeline.candidate_for_source(db, user_id, record.id)
            ) is not None
            outcome = await processor.apply_extraction(
                db,
                user_id,
                record,
                body,
                extraction,
                model=model,
                context=context,
                book=not has_candidate,
            )
            await db.commit()
            stats["outcomes"][outcome.status if not has_candidate else "refreshed"] += 1
        except Exception:  # noqa: BLE001
            await db.rollback()
            stats["failed"] += 1
    stats = {
        key: dict(value) if isinstance(value, Counter) else value for key, value in stats.items()
    }
    return stats


async def _fastag_rows(db: AsyncSession, user_id: str) -> list[tuple[str, str]]:
    """``(row id, account kind)`` of the tolls that may be booked wrong (#565).

    A live, captured, never-edited row whose source email's subject says FASTag and
    that sits on a non-wallet account, or is a wallet ``transfer``. A paired row
    (``counter_account_id`` set) is never one: its debit leg is a recharge.
    """
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == processor.GMAIL_SOURCE,
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.counter_account_id.is_(None),
            FinanceTransaction.direction.in_(("expense", "transfer")),
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    found: list[tuple[str, str]] = []
    for row in result.scalars().all():
        record = await own_money._record_of(db, user_id, row)
        if record is None or not fastag.says_fastag(record.subject):
            continue
        account = await db.get(FinanceAccount, row.account_id) if row.account_id else None
        kind = account.kind if account is not None else "none"
        if kind != "wallet" or row.direction == "transfer":
            found.append((row.id, kind))
    return found


async def fastag_repair(
    db: AsyncSession,
    user_id: str,
    *,
    dry_run: bool,
    llm: LLMClient | None = None,
) -> dict:
    """Re-read mis-booked FASTag tolls and re-book them in place; counts only."""
    rows = await _fastag_rows(db, user_id)
    context = await processor.owner_context(db, user_id, seed=not dry_run)
    stats: dict = {
        "candidates": len(rows),
        "dry_run": dry_run,
        "outcomes": Counter(),
        "moved": Counter(),
    }
    await db.commit()  # never hold a write transaction across the model calls
    if rows:
        llm = llm or get_llm_client(settings.extraction_model)
    model = processor.model_name(llm) if llm is not None else ""
    for row_id, before_kind in rows:
        row = await db.get(FinanceTransaction, row_id)
        record = await own_money._record_of(db, user_id, row) if row is not None else None
        if row is None or record is None:
            stats["outcomes"]["failed"] += 1
            continue
        try:
            body = decrypt_body(record.raw_body_encrypted)
        except Exception:  # noqa: BLE001
            stats["outcomes"]["failed"] += 1
            continue
        record_id, amount_minor = record.id, row.amount_minor
        sender, subject = record.sender, record.subject
        received_at, dkim_domain = record.received_at, record.dkim_domain
        status = row.status
        await db.commit()  # the model call holds no transaction
        try:
            extraction = await extract_email(
                llm,
                sender=sender,
                subject=subject,
                received_at=received_at,
                body=body,
                heads=context.head_names,
                rules=context.rules,
                sender_class=sender_class(dkim_domain),
            )
        except Exception:  # noqa: BLE001
            stats["outcomes"]["failed"] += 1
            continue
        extraction = places.ground_place(extraction, body)
        assessment = verify.assess(
            extraction,
            body=body,
            dkim_domain=dkim_domain,
            received_at=received_at,
            subject=subject,
        )
        if (
            "toll_key" not in assessment.extras
            or assessment.action not in (verify.BOOK, verify.STAGE)
            or assessment.booking_type != "expense"
            or assessment.amount_minor != amount_minor
        ):
            stats["outcomes"]["not_a_toll"] += 1
            continue
        if await _paired(db, user_id, row_id, record_id):
            stats["outcomes"]["paired_left"] += 1  # a recharge's debit leg, not a toll
            continue
        if status != "posted":
            stats["outcomes"]["waiting_left"] += 1  # its open question is the owner's
            continue
        if dry_run:
            stats["outcomes"]["would_fix"] += 1
            stats["moved"][f"{before_kind} -> {assessment.account_kind}"] += 1
            continue
        savepoint = await db.begin_nested()
        try:
            record = await db.get(FinanceSourceRecord, record_id)
            row = await db.get(FinanceTransaction, row_id, populate_existing=True)
            if await pipeline.candidate_for_source(db, user_id, record_id) is None:
                raise LookupError("no candidate")
            await processor.apply_extraction(
                db,
                user_id,
                record,
                body,
                extraction,
                model=model,
                context=context,
                book=False,
            )
            fixed = await requeue._fix_toll(db, user_id, row, context)  # noqa: SLF001
        except Exception:  # noqa: BLE001 - one bad row is skipped, never the run
            await savepoint.rollback()
            stats["outcomes"]["failed"] += 1
            continue
        await savepoint.commit()
        await db.commit()
        stats["outcomes"]["fixed" if fixed else "not_a_toll"] += 1
        if fixed:
            account = await db.get(FinanceAccount, row.account_id)
            stats["moved"][f"{before_kind} -> {account.kind}"] += 1
    return {
        key: dict(value) if isinstance(value, Counter) else value for key, value in stats.items()
    }


async def _paired(db: AsyncSession, user_id: str, row_id: str, record_id: str) -> bool:
    """A recharge's two legs are one move: the row has a counter account, or another leg's
    evidence sits on it (``own_money`` pairs them). A duplicate alert merged into the
    toll is no pair."""
    row = await db.get(FinanceTransaction, row_id)
    if row is not None and row.counter_account_id is not None:
        return True
    result = await db.execute(
        select(FinanceCaptureCandidate.id).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == row_id,
            FinanceCaptureCandidate.source_record_id != record_id,
            FinanceCaptureCandidate.note == own_money._PAIR_NOTE,  # noqa: SLF001
        )
    )
    return result.first() is not None


async def export_fixtures(db: AsyncSession, user: User, *, out: Path, limit: int = 200) -> dict:
    """Write anonymised fixtures for up to ``limit`` emails; returns counts only."""
    records = await _records(db, user.id, 0)
    # Round-robin by kind so a small export still covers every kind of mail.
    by_kind: dict[str, list[FinanceSourceRecord]] = {}
    for record in records:
        by_kind.setdefault(record.kind or "unread", []).append(record)
    chosen: list[FinanceSourceRecord] = []
    while len(chosen) < limit and any(by_kind.values()):
        for bucket in by_kind.values():
            if bucket and len(chosen) < limit:
                chosen.append(bucket.pop(0))

    loaded: list[tuple[FinanceSourceRecord, str, dict | None]] = []
    people: set[str] = set()
    for record in chosen:
        try:
            body = decrypt_body(record.raw_body_encrypted)
        except Exception:  # noqa: BLE001
            continue
        stored = None
        if record.extraction_encrypted:
            try:
                stored = json.loads(decrypt_body(record.extraction_encrypted))
            except Exception:  # noqa: BLE001
                stored = None
        extraction = (stored or {}).get("extraction") or {}
        payee = extraction.get("counterparty")
        if payee and not extraction.get("merchant") and "@" not in payee:
            people.add(payee)  # a payee with no merchant may be a person
        loaded.append((record, body, stored))

    owned = await db.execute(select(FinanceAccount.last4).where(FinanceAccount.user_id == user.id))
    last4s = {last4 for last4 in owned.scalars().all() if last4}
    anonymizer = Anonymizer(owner_names=[user.name or ""], person_names=people, avoid_digits=last4s)
    for _record, body, _stored in loaded:
        anonymizer.learn_names(body)  # a greeting name is replaced in every email
    fixtures = []
    for record, body, stored in loaded:
        fixtures.append(
            {
                "id": f"fixture-{len(fixtures) + 1:04d}",
                "sender": anonymizer.text(record.sender),
                "subject": anonymizer.text(record.subject),
                "dkim": record.dkim_domain,
                "received": record.received_at.isoformat() if record.received_at else None,
                "kind": record.kind,
                "body": anonymizer.text(body),
                "llm": anonymizer.value((stored or {}).get("extraction")),
            }
        )
    payload = json.dumps(
        {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "note": "Anonymised real emails; review before committing as test corpus.",
            "emails": fixtures,
        },
        ensure_ascii=False,
        indent=2,
    )
    survived = leaks(payload, owner_name=user.name, owner_email=user.email, last4s=last4s)
    if survived:
        # Never write a file that still identifies the owner; say what, not the value.
        raise SystemExit(f"Refusing to write fixtures: {', '.join(survived)} survived.")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(payload)
    return {
        "written": len(fixtures),
        "kinds": dict(Counter(f["kind"] or "unread" for f in fixtures)),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.domains.finance.capture.tools")
    commands = parser.add_subparsers(dest="command", required=True)
    rerun = commands.add_parser("reparse", help="re-run extraction over stored evidence")
    rerun.add_argument("--user-email", required=True)
    rerun.add_argument("--dry-run", action="store_true")
    rerun.add_argument("--limit", type=int, default=0, help="newest N emails (0 = all)")
    repair = commands.add_parser("fastag-repair", help="re-book mis-booked FASTag tolls (#565)")
    repair.add_argument("--user-email", required=True)
    repair.add_argument("--dry-run", action="store_true")
    export = commands.add_parser("export-fixtures", help="write anonymised fixtures")
    export.add_argument("--user-email", required=True)
    export.add_argument("--out", required=True, type=Path)
    export.add_argument("--limit", type=int, default=200)
    check = commands.add_parser(
        "cas-check", help="read-only, counts-only check of CAS statements (#359)"
    )
    check.add_argument("--user-email", required=True)
    check.add_argument("--limit", type=int, default=6, help="newest N statements")
    check.add_argument("--shape", action="store_true", help="token-class row skeletons")
    requeue = commands.add_parser("cas-requeue", help="reset read CAS statements to pending (#359)")
    requeue.add_argument("--user-email", required=True)
    return parser


async def _main(argv: Sequence[str]) -> dict:
    from app.core.db import async_session

    args = _parser().parse_args(argv)
    async with async_session() as db:
        user = await find_user(db, args.user_email)
        if args.command == "reparse":
            return await reparse(db, user.id, dry_run=args.dry_run, limit=args.limit)
        if args.command == "fastag-repair":
            return await fastag_repair(db, user.id, dry_run=args.dry_run)
        if args.command == "cas-check":
            return await cas_tools.cas_check(db, user.id, limit=args.limit, shape=args.shape)
        if args.command == "cas-requeue":
            return await cas_tools.cas_requeue(db, user.id)
        return await export_fixtures(db, user, out=args.out, limit=args.limit)


def main(argv: Sequence[str] | None = None) -> None:
    result = asyncio.run(_main(list(sys.argv[1:] if argv is None else argv)))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
