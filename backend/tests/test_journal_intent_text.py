"""Tests for the deterministic intention parser journal mining reuses (#181)."""

from __future__ import annotations

from datetime import date, timedelta

from app.ai.journal_intent_text import intent_sentence, parse_due_date

TODAY = date(2026, 10, 19)  # Monday


def test_intent_sentence_finds_the_first_person_future_claim():
    assert intent_sentence("I'll run Tuesday and Thursday") == "I'll run Tuesday and Thursday"
    assert intent_sentence("I will call the dentist tomorrow.") == (
        "I will call the dentist tomorrow."
    )
    assert (
        intent_sentence("I'm going to start the report today. Then dinner.")
        == "I'm going to start the report today."
    )


def test_intent_sentence_ignores_questions_wishes_and_third_parties():
    assert intent_sentence("Will I run Tuesday?") is None
    assert intent_sentence("I should probably get back into running") is None
    assert intent_sentence("Maybe I'll run Tuesday") is None
    assert intent_sentence("She'll run Tuesday") is None
    assert intent_sentence("Is that a plan?") is None
    assert intent_sentence("") is None


def test_parse_due_date_uses_the_user_local_today():
    assert parse_due_date("I'll run Tuesday", TODAY) == date(2026, 10, 20)
    assert parse_due_date("I'll run Thursday", TODAY) == date(2026, 10, 22)
    assert parse_due_date("I'll call tomorrow", TODAY) == TODAY + timedelta(days=1)
    assert parse_due_date("I'll call today", TODAY) == TODAY
    assert parse_due_date("I'll run on 2026-11-02", TODAY) == date(2026, 11, 2)
    assert parse_due_date("I'll get back into running", TODAY) is None
