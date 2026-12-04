"""#557 T3: the focus pause composer's prompt and parsing, with a fake client."""

from __future__ import annotations

import pytest

from app.ai.focus_pause import (
    PAUSE_REASONS,
    PauseReplyDraft,
    PauseReplyInput,
    PauseTask,
    ThemeMerge,
    ThemeMerges,
    clean_label,
    compose_pause_reply,
    consolidate_theme_labels,
    normalise_label,
)
from app.domains.coaching.reasons import REASONS


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, **kwargs):
        self.calls.append(
            {"prompt": prompt, "system": system_prompt, "model": response_model, **kwargs}
        )
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _input(**overrides) -> PauseReplyInput:
    fields = {
        "answer": "not sure how to start the outline",
        "block_title": "Write the Q4 plan",
        "tasks": (PauseTask(id="t-1", title="Draft the Q4 plan outline"),),
        "themes": ("Didn't know where to begin", "too tired"),
        "opened": "Instagram",
    }
    fields.update(overrides)
    return PauseReplyInput(**fields)


def _draft(**overrides) -> PauseReplyDraft:
    fields = {
        "headline": "Write the three headings you already know",
        "body": "Start with the smallest one.",
        "theme": "not sure how to start",
        "reason": "unclear",
        "split_task_id": "t-1",
    }
    fields.update(overrides)
    return PauseReplyDraft(**fields)


def test_the_reason_vocabulary_is_coachings():
    assert PAUSE_REASONS == REASONS


async def test_prompt_carries_answer_block_tasks_themes_and_the_core_rules():
    llm = FakeLLM(_draft())

    await compose_pause_reply(llm, _input())

    (call,) = llm.calls
    assert call["model"] is PauseReplyDraft
    for text in (
        "not sure how to start the outline",
        "Write the Q4 plan",
        "t-1: Draft the Q4 plan outline",
        "Didn't know where to begin",
        "too tired",
        "Instagram",
    ):
        assert text in call["prompt"]
    system = call["system"].lower()
    assert "one specific next step" in system
    assert "never scold" in system
    assert "owner's own phrasing" in system
    for reason in ("unclear", "too-hard", "capacity"):
        assert reason in system


async def test_prompt_without_block_or_tasks_says_so():
    llm = FakeLLM(_draft(split_task_id=None))

    await compose_pause_reply(llm, _input(block_title=None, tasks=(), themes=()))

    prompt = llm.calls[0]["prompt"]
    assert "(no block title)" in prompt
    assert "(no tasks attached)" in prompt
    assert "(none yet)" in prompt


async def test_parsing_keeps_a_valid_reply():
    result = await compose_pause_reply(FakeLLM(_draft()), _input())

    assert result == _draft()


async def test_parsing_joins_an_existing_label_exactly():
    result = await compose_pause_reply(
        FakeLLM(_draft(theme="  didn't know where to begin. ")), _input()
    )

    assert result.theme == "Didn't know where to begin"


async def test_parsing_cleans_a_new_label_and_the_reply_lines():
    long_label = '"' + "really " * 20 + 'bored"'
    result = await compose_pause_reply(
        FakeLLM(_draft(theme=long_label, headline="Open the doc.\n", body="  Just  one line. ")),
        _input(),
    )

    assert not result.theme.startswith('"')
    assert len(result.theme) <= 60
    assert result.headline == "Open the doc"
    assert result.body == "Just one line."


async def test_parsing_drops_an_unknown_reason_and_a_task_not_in_the_block():
    result = await compose_pause_reply(
        FakeLLM(_draft(reason="Bored", split_task_id="t-404")), _input()
    )

    assert result.reason is None
    assert result.split_task_id is None


async def test_parsing_lower_cases_a_known_reason():
    result = await compose_pause_reply(FakeLLM(_draft(reason="Too-Hard")), _input())

    assert result.reason == "too-hard"


async def test_an_empty_theme_falls_back_to_the_answer():
    result = await compose_pause_reply(FakeLLM(_draft(theme="  ")), _input(answer="bored"))

    assert result.theme == "bored"


async def test_an_empty_reply_is_refused():
    with pytest.raises(ValueError):
        await compose_pause_reply(FakeLLM(_draft(headline=" ")), _input())


async def test_a_client_failure_propagates():
    with pytest.raises(RuntimeError):
        await compose_pause_reply(FakeLLM(RuntimeError("down")), _input())


def test_labels_compare_without_case_spacing_or_end_punctuation():
    assert normalise_label("  Not sure how   to start. ") == normalise_label(
        "not sure how to start"
    )
    assert clean_label("'Too tired!'") == "Too tired"


# --- consolidation -------------------------------------------------------------------


async def test_consolidation_prompt_lists_labels_with_counts():
    llm = FakeLLM(ThemeMerges())

    await consolidate_theme_labels(llm, [("not sure how to start", 4), ("too tired", 1)])

    prompt = llm.calls[0]["prompt"]
    assert '"not sure how to start" (4)' in prompt
    assert '"too tired" (1)' in prompt
    assert "never invent a new label" in llm.calls[0]["system"].lower()


async def test_consolidation_keeps_only_merges_between_real_labels():
    llm = FakeLLM(
        ThemeMerges(
            merges=[
                ThemeMerge(keep="a", absorb=["b", "b", "a", "ghost"]),
                ThemeMerge(keep="invented", absorb=["c"]),
                ThemeMerge(keep="c", absorb=["b"]),
                ThemeMerge(keep="d", absorb=[]),
            ]
        )
    )

    result = await consolidate_theme_labels(llm, [("a", 3), ("b", 2), ("c", 1), ("d", 1)])

    assert result == ThemeMerges(merges=[ThemeMerge(keep="a", absorb=["b"])])


async def test_consolidation_needs_two_labels():
    llm = FakeLLM(ThemeMerges())

    assert await consolidate_theme_labels(llm, [("a", 3)]) == ThemeMerges()
    assert llm.calls == []
