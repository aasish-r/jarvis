import pytest

from app.ai.feedback_learning_extractor import (
    FeedbackLearningExtractor,
    LearningDraft,
    derive_polarity,
)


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


def test_polarity_high_ratings_followed():
    assert derive_polarity(5, 5) == "followed"
    assert derive_polarity(4, 4) == "followed"


def test_polarity_low_ratings_drifted():
    assert derive_polarity(2, 2) == "drifted"


def test_polarity_neutral_noticed():
    assert derive_polarity(3, 4) == "noticed"


@pytest.mark.asyncio
async def test_extractor_returns_draft_when_llm_extracts():
    draft = LearningDraft(
        extracted=True,
        title="Pre-email mornings",
        lesson="Starting deep work before opening email yields noticeably deeper focus.",
        trigger_pattern="Checking email first",
        reframe="Open email at 11, not 9",
        jarvis_reminder=None,
        tags=["focus"],
    )
    llm = FakeLLM(draft)
    extractor = FeedbackLearningExtractor(llm)
    result = await extractor.extract(_block_dict(), _feedback_dict("flowed before email"))
    assert result is not None
    assert result.title == "Pre-email mornings"
    assert derive_polarity(4, 5) == "followed"


@pytest.mark.asyncio
async def test_extractor_returns_none_when_not_extracted():
    llm = FakeLLM(LearningDraft(extracted=False, title="", lesson=""))
    extractor = FeedbackLearningExtractor(llm)
    result = await extractor.extract(_block_dict(), _feedback_dict("fine"))
    assert result is None


@pytest.mark.asyncio
async def test_extractor_skips_empty_note():
    llm = FakeLLM(LearningDraft(extracted=True, title="x", lesson="y"))
    extractor = FeedbackLearningExtractor(llm)
    result = await extractor.extract(_block_dict(), _feedback_dict(None))
    assert result is None
    assert llm.calls == []
