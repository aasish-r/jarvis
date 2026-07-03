import pytest

from app.ai.focus_coach_composer import ComposedSuggestion, FocusCoachComposer
from app.domains.mental.schemas import FocusSignal


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def complete(self, prompt, response_model=None, system_prompt=None):
        self.calls.append({"prompt": prompt, "system": system_prompt})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _signal() -> FocusSignal:
    return FocusSignal(
        kind="time_of_day_quality",
        headline="Your afternoons are heavier",
        body="Mean focus 2.1 in the afternoon vs 4.0 overall.",
        evidence="focus_rating by time-of-day, last 2 weeks",
        comparison={"best_bucket": "morning"},
    )


async def test_composer_returns_composed_headline_body():
    llm = FakeLLM(
        ComposedSuggestion(headline="Mornings are your edge", body="Move deep work before noon.")
    )
    composer = FocusCoachComposer(llm)
    result = await composer.compose(_signal(), trend_context={"window_weeks": 2})
    assert result.headline == "Mornings are your edge"
    assert "noon" in result.body


async def test_composer_passes_signal_into_prompt():
    llm = FakeLLM(ComposedSuggestion(headline="x", body="y"))
    composer = FocusCoachComposer(llm)
    await composer.compose(_signal(), trend_context={"window_weeks": 2})
    call = llm.calls[0]
    combined = call["system"] + "\n" + call["prompt"]
    assert "afternoons" in combined.lower()
    assert "focus_rating by time-of-day" in combined


async def test_composer_raises_on_llm_failure():
    llm = FakeLLM(RuntimeError("boom"))
    composer = FocusCoachComposer(llm)
    with pytest.raises(RuntimeError):
        await composer.compose(_signal(), trend_context={"window_weeks": 2})
