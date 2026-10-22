import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem, JudgeDecision


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


class _FakeSuggestion:
    """Light stand-in for a Suggestion ORM instance."""

    def __init__(
        self, id: str, type: str, status: str, body_text: str, parsed_data: dict | None = None
    ):
        self.id = id
        self.type = type
        self.status = status
        self.body_text = body_text
        self.parsed_data = parsed_data or {}


@pytest.mark.asyncio
async def test_judge_empty_existing_returns_empty():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={}, confidence=0.9)]
    decisions = await judge.judge(existing=[], new_items=new_items)
    assert decisions == []


@pytest.mark.asyncio
async def test_judge_empty_new_items_returns_empty():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma")]
    decisions = await judge.judge(existing=existing, new_items=[])
    assert decisions == []


@pytest.mark.asyncio
async def test_judge_no_shared_types_returns_empty():
    """If no type appears on both sides, judge doesn't call LLM."""
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "workout", "pending", "Ran 5k")]
    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={}, confidence=0.9)]

    with patch("app.ai.llm.acompletion") as mock:
        decisions = await judge.judge(existing=existing, new_items=new_items)
        assert mock.call_count == 0
    assert decisions == []


@pytest.mark.asyncio
async def test_judge_returns_valid_decision():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma", {"title": "Call amma"})]
    new_items = [
        ExtractedItem(
            type="task", body_text="Phone amma", parsed_data={"title": "Phone amma"}, confidence=0.9
        )
    ]

    response = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": "a", "merge_preferred": "existing"}]}
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 1
    assert decisions[0] == JudgeDecision(new_index=0, match_id="a", merge_preferred="existing")


@pytest.mark.asyncio
async def test_judge_rejects_hallucinated_match_id():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma")]
    new_items = [ExtractedItem(type="task", body_text="Phone amma", parsed_data={}, confidence=0.9)]

    # LLM returns an id that wasn't in existing
    response = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": "zzz-fake", "merge_preferred": "new"}]}
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 1
    # Hallucinated match_id coerced to None
    assert decisions[0].match_id is None


@pytest.mark.asyncio
async def test_judge_fills_missing_new_indices():
    """If the LLM drops a decision, judge fills it with match_id=None."""
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [_FakeSuggestion("a", "task", "pending", "Call amma")]
    new_items = [
        ExtractedItem(type="task", body_text="Phone amma", parsed_data={}, confidence=0.9),
        ExtractedItem(type="task", body_text="Email bhabhi", parsed_data={}, confidence=0.9),
    ]

    # LLM only returned a decision for index 0
    response = json.dumps(
        {"decisions": [{"new_index": 0, "match_id": "a", "merge_preferred": "existing"}]}
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 2
    indices = {d.new_index for d in decisions}
    assert indices == {0, 1}
    by_idx = {d.new_index: d for d in decisions}
    assert by_idx[0].match_id == "a"
    assert by_idx[1].match_id is None  # filled as "no match"


@pytest.mark.asyncio
async def test_judge_deduplicates_repeated_new_indices():
    """If the LLM duplicates a new_index, only the first is kept."""
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    existing = [
        _FakeSuggestion("a", "task", "pending", "Call amma"),
        _FakeSuggestion("b", "task", "pending", "Email bhabhi"),
    ]
    new_items = [ExtractedItem(type="task", body_text="Phone amma", parsed_data={}, confidence=0.9)]

    response = json.dumps(
        {
            "decisions": [
                {"new_index": 0, "match_id": "a", "merge_preferred": "existing"},
                {"new_index": 0, "match_id": "b", "merge_preferred": "new"},
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(existing=existing, new_items=new_items)

    assert len(decisions) == 1
    assert decisions[0].match_id == "a"  # first one kept


@pytest.mark.asyncio
async def test_judge_accepts_matched_record_for_a_materialized_record():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={}, confidence=0.9)]
    response = json.dumps(
        {
            "decisions": [
                {
                    "new_index": 0,
                    "match_id": None,
                    "matched_record": {"kind": "task", "id": "t1"},
                }
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(
            existing=[],
            new_items=new_items,
            records=[{"kind": "task", "id": "t1", "summary": "Call amma — confirmed"}],
        )

    assert len(decisions) == 1
    assert decisions[0].matched_record == {"kind": "task", "id": "t1"}
    assert decisions[0].match_id is None


@pytest.mark.asyncio
async def test_judge_accepts_a_matched_active_task_and_keeps_merge_preference():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={}, confidence=0.9)]
    response = json.dumps(
        {
            "decisions": [
                {
                    "new_index": 0,
                    "matched_record": {"kind": "task", "id": "t9"},
                    "merge_preferred": "new",
                }
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(
            existing=[],
            new_items=new_items,
            active_tasks=[{"id": "t9", "title": "Call amma", "status": "confirmed"}],
        )

    assert decisions[0].matched_record == {"kind": "task", "id": "t9"}
    assert decisions[0].merge_preferred == "new"


@pytest.mark.asyncio
async def test_judge_rejects_hallucinated_matched_record():
    from app.ai.suggestion_judge import SuggestionJudge

    client = LiteLLMClient(model="test-model")
    judge = SuggestionJudge(client)

    new_items = [ExtractedItem(type="task", body_text="Call amma", parsed_data={}, confidence=0.9)]
    response = json.dumps(
        {
            "decisions": [
                {
                    "new_index": 0,
                    "matched_record": {"kind": "task", "id": "zzz-fake"},
                }
            ]
        }
    )
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(response)):
        decisions = await judge.judge(
            existing=[],
            new_items=new_items,
            records=[{"kind": "task", "id": "t1", "summary": "Call amma — confirmed"}],
        )

    assert decisions[0].matched_record is None
    assert decisions[0].match_id is None
    assert decisions[0].merge_preferred is None
