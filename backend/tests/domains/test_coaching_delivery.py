"""Tests for the coaching delivery policy (#177).

Covers the tier per signal kind, the bell-only surface mapping, decay with
silence, the "the model cannot choose a tier" guarantee, the no-interrupt rule,
and that computing a delivery plan reads state but writes nothing.
"""

from __future__ import annotations

import ast
import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.effects import drain_effects
from app.domains.coaching import delivery
from app.domains.coaching.delivery import (
    DEFAULT_TIER,
    INSTANT_ALLOWLIST,
    DeliverySurface,
    DeliveryTier,
    compute_delivery,
    delivery_for,
    may_prepend_to_reply,
    tier_for_kind,
)
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.service import record_signal_outcome, record_signal_raised
from app.domains.coaching.signals import COOLDOWN_PATTERN, PRIORITY_PATTERN, Signal
from app.domains.notifications.models import Notification
from app.domains.suggestions.models import Suggestion

NOW = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)
# Nominal tiers for the two representative kinds used throughout.
INSTANT_KIND = "commitment_due"
DIGEST_KIND = "pattern_demo"


def _signal(**overrides) -> Signal:
    base = dict(
        kind=DIGEST_KIND,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=3,
        minimum=3,
        statement="Two of your last three Tuesday runs were missed.",
        question="Want to move Tuesday?",
        cooldown=COOLDOWN_PATTERN,
    )
    base.update(overrides)
    return Signal(**base)


def _state(outcome: str | None) -> CoachingSignalState:
    return CoachingSignalState(
        user_id="user-1",
        kind=DIGEST_KIND,
        ref_type="",
        ref_id="",
        last_outcome=outcome,
    )


# --- Tier per kind ----------------------------------------------------------


def test_allowlisted_kinds_are_instant_and_everything_else_defaults_to_digest():
    assert frozenset({"commitment_due", "schedule_collision", "safety"}) == INSTANT_ALLOWLIST
    assert DEFAULT_TIER is DeliveryTier.DIGEST

    for kind in INSTANT_ALLOWLIST:
        assert tier_for_kind(kind) is DeliveryTier.INSTANT
    for kind in ("journal_offer", "pattern_demo", "goal_slippage", "made_up_kind"):
        assert tier_for_kind(kind) is DeliveryTier.DIGEST


def test_instant_is_a_priority_bell_item_and_never_a_push():
    plan = compute_delivery(_signal(kind=INSTANT_KIND))

    assert plan.tier is DeliveryTier.INSTANT
    assert plan.surface is DeliverySurface.PRIORITY_BELL
    assert plan.is_priority_bell is True
    assert plan.pushes is False


def test_default_and_decayed_tiers_map_to_their_parking_surfaces():
    assert compute_delivery(_signal()).surface is DeliverySurface.DIGEST
    assert compute_delivery(_signal(), _state("ignored")).surface is DeliverySurface.BELL


# --- The model cannot choose or promote a tier ------------------------------


def test_signal_has_no_tier_field_and_delivery_takes_no_tier_argument():
    assert "tier" not in {field.name for field in dataclasses.fields(Signal)}

    with pytest.raises(TypeError):
        compute_delivery(_signal(), tier=DeliveryTier.INSTANT)  # type: ignore[call-arg]


def test_severity_cannot_promote_a_kind():
    critical_pattern = _signal(kind=DIGEST_KIND, severity="critical")
    assert compute_delivery(critical_pattern).tier is DeliveryTier.DIGEST


def test_plan_is_frozen():
    plan = compute_delivery(_signal())
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.tier = DeliveryTier.INSTANT  # type: ignore[misc]


# --- No-interrupt rule ------------------------------------------------------


def test_no_surface_is_the_conversation():
    assert set(DeliverySurface) == {
        DeliverySurface.PRIORITY_BELL,
        DeliverySurface.DIGEST,
        DeliverySurface.BELL,
    }
    assert "conversation" not in {surface.value for surface in DeliverySurface}
    assert may_prepend_to_reply() is False

    for kind in (INSTANT_KIND, DIGEST_KIND):
        plan = compute_delivery(_signal(kind=kind))
        assert plan.pushes is False
        assert not hasattr(plan, "conversation")
        assert not hasattr(plan, "reply")


# --- Decay with silence -----------------------------------------------------


def test_one_ignore_demotes_one_step():
    instant = compute_delivery(_signal(kind=INSTANT_KIND), _state("ignored"))
    assert instant.tier is DeliveryTier.DIGEST
    assert instant.surface is DeliverySurface.DIGEST

    digest = compute_delivery(_signal(kind=DIGEST_KIND), _state("ignored"))
    assert digest.tier is DeliveryTier.QUIET
    assert digest.surface is DeliverySurface.BELL

    # Quiet is the floor: further silence cannot demote past it.
    assert compute_delivery(_signal(), _state("ignored")).tier is DeliveryTier.QUIET


def test_engagement_restores_the_nominal_tier_but_never_above_it():
    instant = _signal(kind=INSTANT_KIND)
    digest = _signal(kind=DIGEST_KIND)

    for outcome in ("answered", "kept", "moved", "dropped"):
        assert compute_delivery(instant, _state(outcome)).tier is DeliveryTier.INSTANT
        assert compute_delivery(digest, _state(outcome)).tier is DeliveryTier.DIGEST

    # A signal with no state row has not been ignored: nominal.
    assert compute_delivery(instant, None).tier is DeliveryTier.INSTANT
    assert compute_delivery(digest, None).tier is DeliveryTier.DIGEST


# --- The persisted seam -----------------------------------------------------


async def test_delivery_for_reads_the_persisted_outcome_without_writing(db, sample_user):
    signal = _signal(kind=INSTANT_KIND, ref_type="commitment", ref_id="c1")

    drain_effects()
    assert (await delivery_for(db, sample_user.id, signal)).tier is DeliveryTier.INSTANT
    assert drain_effects() == []
    rows = (
        await db.scalars(
            select(CoachingSignalState).where(CoachingSignalState.user_id == sample_user.id)
        )
    ).all()
    assert rows == []

    await record_signal_raised(db, sample_user.id, signal, now=NOW)
    await record_signal_outcome(db, sample_user.id, signal, "ignored", now=NOW)
    drain_effects()

    plan = await delivery_for(db, sample_user.id, signal)
    assert plan.tier is DeliveryTier.DIGEST
    assert drain_effects() == []


async def test_delivery_creates_no_bell_or_notification_rows(db, sample_user):
    for kind in (INSTANT_KIND, DIGEST_KIND):
        await delivery_for(db, sample_user.id, _signal(kind=kind))

    assert list((await db.scalars(select(Suggestion))).all()) == []
    assert list((await db.scalars(select(Notification))).all()) == []


def test_delivery_module_has_no_notification_or_push_imports():
    source = Path(delivery.__file__).read_text()
    imported: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
        elif isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)

    assert not [
        module
        for module in imported
        if "notification" in module
        or "channels" in module
        or "web_push" in module
        or "fcm" in module
    ]
