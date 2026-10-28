"""The ADR-0039 duplicate judge runs on the configured cheap tier (#313).

The judge fires on the highest-volume create gesture (every create that has
candidate tasks), so it must not silently become a full completion on the primary
model. ``Settings.task_similarity_model`` names the tier explicitly:
``LLM_SIMPLE_MODEL`` first, then the extraction tier, and the primary model only
when neither cheap tier is configured at all.

The call-site wiring (the service/capability building the client with this alias
and ``find_similar_tasks`` never constructing its own) is asserted in
``tests/test_task_duplicate_guard.py``; the recorded telemetry is asserted in
``tests/test_llm_telemetry.py``.
"""

from app.config import Settings


def _settings(**overrides) -> Settings:
    """Settings with no env file, so the tier tests see only what they pass."""
    values = {
        "llm_model": "primary/model",
        "llm_simple_model": None,
        "llm_extraction_model": None,
        "llm_planning_model": None,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_the_similarity_judge_prefers_the_simple_tier():
    settings = _settings(
        llm_simple_model="cheap/simple",
        llm_extraction_model="cheap/extraction",
    )

    assert settings.task_similarity_model == "cheap/simple"


def test_the_similarity_judge_falls_back_to_the_extraction_tier():
    settings = _settings(llm_extraction_model="cheap/extraction")

    assert settings.task_similarity_model == "cheap/extraction"


def test_the_similarity_judge_uses_the_primary_model_only_as_a_last_resort():
    settings = _settings()

    assert settings.task_similarity_model == "primary/model"
