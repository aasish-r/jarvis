"""AC18: reflections treat "Jarvis asked" lines as Jarvis's own questions (#549)."""

from __future__ import annotations

import json

import pytest

from app.ai.prompts import (
    daily_reflection_prompt,
    monthly_reflection_prompt,
    weekly_summary_prompt,
)

ENTRY = (
    "Ran 5k before lunch.\n\n"
    "Jarvis asked: What made the run feel easy?\n"
    "Slept well and skipped coffee.\n"
)
QUESTION = "What made the run feel easy?"


def _entries() -> list[dict]:
    return [{"date": "2026-10-20", "text": ENTRY}]


def _user_json(user: str) -> list[dict]:
    block = user.split("Journal entries")[1].split(":\n", 1)[1].split("\n\n", 1)[0]
    return json.loads(block)


def _assert_split(system: str, user: str) -> None:
    assert "Jarvis asked" in system
    assert "never quote" in system.lower()
    entry = _user_json(user)[0]
    assert QUESTION not in entry["text"]
    assert entry["text"] == "Ran 5k before lunch.\nSlept well and skipped coffee."
    assert entry["jarvis_asked"] == [
        {"question": QUESTION, "answer": "Slept well and skipped coffee."}
    ]


def test_weekly_summary_separates_questions_from_the_owners_words():
    system, user = weekly_summary_prompt("Sam", 3, _entries(), {}, [])
    _assert_split(system, user)


def test_monthly_reflection_separates_questions_from_the_owners_words():
    system, user = monthly_reflection_prompt("Sam", 3, _entries(), {}, [])
    _assert_split(system, user)


def test_daily_reflection_tells_the_model_whose_words_asked_lines_are():
    system, user = daily_reflection_prompt(
        "Sam", 3, {"journal_entries": _entries()}, digest_items=None
    )
    assert "Jarvis asked" in system
    entry = json.loads(user.split("Day's data:\n", 1)[1])["journal_entries"][0]
    assert QUESTION not in entry["text"]
    assert entry["jarvis_asked"][0]["answer"] == "Slept well and skipped coffee."


@pytest.mark.parametrize("builder", [weekly_summary_prompt, monthly_reflection_prompt])
def test_entries_without_asked_lines_pass_through_unchanged(builder):
    entries = [{"date": "2026-10-20", "text": "Plain day."}]
    _, user = builder("Sam", 3, entries, {}, [])
    assert _user_json(user) == entries
