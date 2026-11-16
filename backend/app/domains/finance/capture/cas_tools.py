"""Owner-run checks of the CAS holdings import against real statements (#359).

``cas-check`` is read-only and prints **counts only** — never a value, a name,
an ISIN, a folio or any statement text — so its output can be pasted into an
issue. It answers "does the parser read my real statements?":

* **senders** — CAS-looking mail by DKIM domain: trusted (on the CAS
  allowlist)?, how many emails, PDFs and statement rows.
* **statements** (newest first) — fetched and opened again in memory:
  encrypted?, which password opened it (``empty`` / ``depository`` / ``rta``),
  pages, characters, layout, as-of month, whole-PAN or partial, ISIN tokens
  found vs check-digit valid, holdings parsed / unparsed / redeemed by section
  and kind, rows without an account ref, rows built from continuation lines,
  a histogram of each row's trailing token class, and the parsed total against
  the statement's own grand total ("match" or the gap in %).
* **cross_scope** — ISINs held in both scopes' stored rows, and how many of
  those have folio numbers that do not line up.
* ``--shape`` adds each ISIN row as a token-class skeleton
  (``I W W R N N N -N N``: ISIN, word, ref, number, negative, ``X`` for NA,
  ``$`` for a currency sign) — the layout without the content.

``cas-requeue`` puts the owner's read statements back to ``pending`` so a parser
fix re-applies on the next pass.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from email.utils import parseaddr

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture import cas_import, gmail_client
from app.domains.finance.capture.cas import cas_kind_for_domain, looks_like_cas, scope_of
from app.domains.finance.capture.cas_parser import folio_base
from app.domains.finance.capture.models import FinanceCasStatement, FinanceSourceRecord
from app.domains.finance.models import FinanceHolding

_CAS_HINTS = ("nsdl", "cdsl", "cams", "kfin", "karvy", "mfcentral")


def _from_domain(sender: str | None) -> str:
    return parseaddr(sender or "")[1].rpartition("@")[2].lower()


def _cas_looking(record: FinanceSourceRecord) -> bool:
    domains = f"{record.dkim_domain or ''} {_from_domain(record.sender)}"
    return any(hint in domains for hint in _CAS_HINTS) or looks_like_cas(
        record.kind, record.subject
    )


async def _sender_report(db: AsyncSession, user_id: str) -> list[dict]:
    records = (
        (
            await db.execute(
                select(FinanceSourceRecord).where(
                    FinanceSourceRecord.user_id == user_id,
                    FinanceSourceRecord.source == "gmail",
                )
            )
        )
        .scalars()
        .all()
    )
    statement_ids = set(
        (
            await db.execute(
                select(FinanceCasStatement.source_record_id).where(
                    FinanceCasStatement.user_id == user_id
                )
            )
        )
        .scalars()
        .all()
    )
    rows: dict[str, dict] = {}
    for record in records:
        if not _cas_looking(record):
            continue
        domain = record.dkim_domain or f"(no DKIM; From {_from_domain(record.sender) or '?'})"
        row = rows.setdefault(
            domain,
            {
                "dkim_domain": domain,
                "trusted": cas_kind_for_domain(record.dkim_domain) is not None,
                "emails": 0,
                "pdfs": 0,
                "statements": 0,
            },
        )
        row["emails"] += 1
        row["pdfs"] += len(cas_import.pdf_attachments(record))
        row["statements"] += int(record.id in statement_ids)
    return sorted(rows.values(), key=lambda row: -row["emails"])


def _total_check(parsed_minor: int, stated_minor: int | None) -> str:
    if not stated_minor:
        return "no stated total"
    if abs(parsed_minor - stated_minor) <= 100:
        return "match"
    return f"gap {abs(parsed_minor - stated_minor) * 100 / stated_minor:.1f}%"


def _statement_report(outcome: cas_import.ReadOutcome, *, shape: bool) -> dict:
    report: dict = {
        "encrypted": outcome.encrypted,
        "opened_with": outcome.opened_with,
        "pages": outcome.pages,
        "chars": outcome.chars,
        "read_status": outcome.status or "cas",
    }
    parsed = outcome.parsed
    if parsed is None or not parsed.is_cas:
        return report
    by_section: dict[str, Counter] = {}
    for row in parsed.rows:
        counts = by_section.setdefault(row.section, Counter())
        counts["redeemed" if row.redeemed else "parsed" if row.parsed else "unparsed"] += 1
    trailing = Counter(row.skeleton.split()[-1] for row in parsed.rows if row.skeleton)
    total = sum(holding.value_minor for holding in parsed.holdings)
    report.update(
        {
            "layout": parsed.layout,
            "as_of_month": parsed.as_of.strftime("%Y-%m") if parsed.as_of else None,
            "whole_pan": parsed.full,
            "isin_tokens": parsed.isin_tokens,
            "isin_valid": parsed.isin_valid,
            "holdings": len(parsed.holdings),
            "unparsed": parsed.unparsed,
            "by_section": {key: dict(value) for key, value in sorted(by_section.items())},
            "by_kind": dict(Counter(holding.kind for holding in parsed.holdings)),
            "without_account_ref": sum(1 for h in parsed.holdings if not h.account_ref),
            "from_continuation_lines": sum(
                1 for row in parsed.rows if row.parsed and row.continuation_lines
            ),
            "trailing_tokens": dict(trailing),
            "total_check": _total_check(total, parsed.stated_total_minor),
        }
    )
    if shape:
        report["shape"] = [
            f"{'ok ' if row.parsed else 'redeemed ' if row.redeemed else 'NO '}"
            f"{row.section}: {row.skeleton}"
            for row in parsed.rows
        ]
    return report


async def _cross_scope(db: AsyncSession, user_id: str) -> dict:
    rows = (
        (
            await db.execute(
                select(FinanceHolding)
                .join(FinanceCasStatement, FinanceCasStatement.id == FinanceHolding.statement_id)
                .where(
                    FinanceHolding.user_id == user_id,
                    FinanceCasStatement.status.in_(("ok", "pending")),
                )
            )
        )
        .scalars()
        .all()
    )
    folios: dict[str, dict[str, set]] = {}
    for row in rows:
        scope = scope_of(row.cas_kind)
        folios.setdefault(row.isin, {}).setdefault(scope, set()).add(folio_base(row.account_ref))
    both = {isin: scopes for isin, scopes in folios.items() if len(scopes) == 2}
    unmatched = sum(1 for scopes in both.values() if scopes["depository"] != scopes["rta"])
    return {"isins_in_both": len(both), "unmatched_folio_keys": unmatched}


async def cas_check(
    db: AsyncSession,
    user_id: str,
    *,
    limit: int = 6,
    shape: bool = False,
    fetcher: Callable = gmail_client.fetch_attachment,
) -> dict:
    """Read-only, counts-only report on the owner's CAS mail (see module doc)."""
    senders = await _sender_report(db, user_id)
    stored = Counter(
        (
            await db.execute(
                select(FinanceCasStatement.status).where(FinanceCasStatement.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    statements = (
        await db.execute(
            select(FinanceCasStatement, FinanceSourceRecord)
            .join(
                FinanceSourceRecord, FinanceSourceRecord.id == FinanceCasStatement.source_record_id
            )
            .where(FinanceCasStatement.user_id == user_id, FinanceSourceRecord.user_id == user_id)
            .order_by(FinanceCasStatement.received_at.desc())
            .limit(limit)
        )
    ).tuples()
    # Plain values only: the read transaction ends before any network call.
    jobs = [
        (
            {
                "stored_status": statement.status,
                "cas_kind": statement.cas_kind,
                "received_month": (
                    statement.received_at.strftime("%Y-%m") if statement.received_at else None
                ),
                "pdf_attachments": len(cas_import.pdf_attachments(record)),
            },
            cas_import.Job(
                statement_id=statement.id,
                cas_kind=statement.cas_kind,
                message_id=record.external_message_id,
                received_at=record.received_at,
                attachments=cas_import.pdf_attachments(record),
            ),
        )
        for statement, record in statements
    ]
    token = await cas_import.gmail_token(db, user_id)
    passwords = await cas_import.stored_passwords(db, user_id)
    cross_scope = await _cross_scope(db, user_id)
    await db.rollback()  # read-only: nothing to keep

    reports: list[dict] = []
    for base, job in jobs:
        if token is None:
            reports.append({**base, "read_status": "no Gmail connection"})
            continue
        try:
            outcome = await cas_import.read_statement(fetcher, token, job, passwords)
        except Exception as exc:  # noqa: BLE001 - report, never crash the check
            reports.append({**base, "read_status": f"fetch failed ({type(exc).__name__})"})
            continue
        reports.append({**base, **_statement_report(outcome, shape=shape)})
    return {
        "senders": senders,
        "stored_statuses": dict(stored),
        "statements": reports,
        "cross_scope": cross_scope,
        "passwords_set": sorted(passwords),
    }


async def cas_requeue(db: AsyncSession, user_id: str) -> dict:
    """Reset read statements to ``pending`` so the next pass re-applies the parser."""
    count = await cas_import.requeue(db, user_id)
    await db.commit()
    return {"requeued": count}
