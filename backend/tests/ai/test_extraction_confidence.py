import pytest
from pydantic import ValidationError

from app.ai.prompts import extraction_prompt
from app.ai.schemas import ExtractedItem


def test_extracted_item_rejects_invalid_confidence():
    with pytest.raises(ValidationError):
        ExtractedItem(type="weight", body_text="92.6kg", parsed_data={}, confidence=1.1)


def test_extraction_prompt_requires_item_confidence():
    system, _ = extraction_prompt("Weight is 92.6kg", {"has_fitness": True}, [])

    assert "confidence: number from 0.0 to 1.0" in system
