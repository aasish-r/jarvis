"""Seam 2: the coaching commitment Capabilities (#176).

Routing is the point of this file: "I'll run Tuesday and Thursday" matches the
fitness namespace via "run", so the coaching tools must be ``always_available``
or capture is impossible on the most natural phrasing. The capability runs are
exercised against the real test database.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.coaching import CommitInput, ResolveInput
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.routing import CapabilityRouter
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import Commitment
from app.domains.coaching.reasons import CommitmentReason

TODAY = date(2026, 10, 19)


def _ctx(db, user, *, today: date = TODAY, message_id: str | None = "message-1"):
    return CapabilityContext(db=db, user_id=user.id, today=today, message_id=message_id)


def _exposed(message: str) -> set[str]:
    decision = CapabilityRouter().route(message, build_default_registry())
    return {capability.name for capability in decision.capabilities}


async def _rows(db, user_id: str) -> list[Commitment]:
    result = await db.execute(select(Commitment).where(Commitment.user_id == user_id))
    return list(result.scalars().all())


def test_both_capabilities_are_always_available():
    registry = build_default_registry()
    for name in ("coaching.commit", "coaching.resolve"):
        capability = registry.get(name)
        assert capability is not None
        assert capability.always_available is True
        assert capability.permission_scope.value == "write"


def test_natural_commitment_phrasing_exposes_coaching_tools_even_when_fitness_matches():
    decision = CapabilityRouter().route("I'll run Tuesday and Thursday", build_default_registry())
    exposed = {capability.name for capability in decision.capabilities}

    # The sentence really does route to fitness via "run"...
    assert "fitness" in decision.namespaces
    # ...and the coaching tools survive that subsetting.
    assert {"coaching.commit", "coaching.resolve"} <= exposed


def test_coaching_tools_are_exposed_on_an_unmatched_phrase_too():
    assert {"coaching.commit", "coaching.resolve"} <= _exposed("ok thanks")


@pytest.mark.asyncio
async def test_commit_capability_stores_provenance_from_the_message_seam(db, sample_user):
    capability = build_default_registry().get("coaching.commit")
    result = await capability.run(
        _ctx(db, sample_user, message_id="user-message-42"),
        CommitInput(what="run Tuesday and Thursday", due_at=date(2026, 10, 20)),
    )

    assert result.output["status"] == "open"
    assert result.output["check_back_at"] == "2026-10-21"
    commitment = (await _rows(db, sample_user.id))[0]
    assert commitment.id == result.output["commitment_id"]
    assert commitment.source_message_id == "user-message-42"
    assert commitment.origin == "conversation"
    assert commitment.what == "run Tuesday and Thursday"
    assert commitment.due_at == date(2026, 10, 20)


@pytest.mark.asyncio
async def test_commit_capability_is_idempotent_for_one_message(db, sample_user):
    capability = build_default_registry().get("coaching.commit")
    context = _ctx(db, sample_user, message_id="message-1")
    params = CommitInput(what="run Tuesday and Thursday")

    await capability.run(context, params)
    await capability.run(context, params)

    rows = await _rows(db, sample_user.id)
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_commit_capability_links_a_ref(db, sample_user):
    capability = build_default_registry().get("coaching.commit")
    result = await capability.run(
        _ctx(db, sample_user),
        CommitInput(what="ship the report", ref_type="task", ref_id="task-9"),
    )
    commitment = (await _rows(db, sample_user.id))[0]
    assert commitment.ref_type == "task"
    assert commitment.ref_id == "task-9"
    assert result.output["commitment_id"] == commitment.id


@pytest.mark.asyncio
async def test_resolve_capability_closes_with_the_reason(db, sample_user):
    commitment = await commitments_service.create_commitment(
        db, sample_user.id, what="run twice", due_at=TODAY, today=TODAY
    )
    capability = build_default_registry().get("coaching.resolve")
    result = await capability.run(
        _ctx(db, sample_user),
        ResolveInput(
            commitment_id=commitment.id,
            status="dropped",
            reason=CommitmentReason.capacity,
            note="work exploded",
        ),
    )

    assert result.output["status"] == "dropped"
    assert result.output["reason"] == "capacity"
    await db.refresh(commitment)
    assert commitment.note == "work exploded"
    assert commitment.status == "dropped"


@pytest.mark.asyncio
async def test_resolve_capability_rejects_a_missing_reason(db, sample_user):
    commitment = await commitments_service.create_commitment(
        db, sample_user.id, what="run twice", today=TODAY
    )
    capability = build_default_registry().get("coaching.resolve")
    with pytest.raises(ValueError, match="reason"):
        await capability.run(
            _ctx(db, sample_user),
            ResolveInput(commitment_id=commitment.id, status="moved"),
        )
