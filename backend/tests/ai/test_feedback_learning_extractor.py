import pytest

from app.ai.feedback_learning_extractor import FeedbackLessonExtractor, LessonDraft


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def complete(self, prompt, response_model=None, system_prompt=None):
        self.calls.append({"prompt": prompt, "system": system_prompt})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _block_dict():
    return {
        "title": "Deep work",
        "block_type": "focus",
        "effort_category": "deep_work",
        "starts_at": "2026-07-03T09:00:00",
    }


def _feedback_dict(note):
    return {"focus_rating": 4, "work_rating": 5, "note": note}


@pytest.mark.asyncio
async def test_extractor_returns_draft_when_llm_extracts():
    llm = FakeLLM(LessonDraft(extracted=True, lesson="I focus better before lunch."))
    result = await FeedbackLessonExtractor(llm).extract(
        _block_dict(), _feedback_dict("I focus better before lunch")
    )
    assert result is not None
    assert result.lesson == "I focus better before lunch."
    assert "I focus better before lunch" in llm.calls[0]["prompt"]


@pytest.mark.asyncio
async def test_extractor_returns_none_when_not_extracted():
    llm = FakeLLM(LessonDraft(extracted=False))
    assert await FeedbackLessonExtractor(llm).extract(_block_dict(), _feedback_dict("fine")) is None


@pytest.mark.asyncio
async def test_extractor_returns_none_for_a_blank_lesson():
    llm = FakeLLM(LessonDraft(extracted=True, lesson="  "))
    assert await FeedbackLessonExtractor(llm).extract(_block_dict(), _feedback_dict("x")) is None


@pytest.mark.asyncio
async def test_extractor_skips_empty_note():
    llm = FakeLLM(LessonDraft(extracted=True, lesson="y"))
    assert await FeedbackLessonExtractor(llm).extract(_block_dict(), _feedback_dict(None)) is None
    assert llm.calls == []
