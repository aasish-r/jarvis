import pytest


@pytest.mark.parametrize(
    "text,expected",
    [
        ("done", "complete"),
        ("✅", "complete"),
        ("complete", "complete"),
        ("mark done", "complete"),
        ("skip", "skip"),
        ("skipped", "skip"),
        ("not today", "skip"),
    ],
)
def test_classify_keyword(text, expected):
    from app.domains.telegram.reply_classifier import classify_keyword

    result = classify_keyword(text)
    assert result is not None
    assert result["action"] == expected


def test_classify_keyword_returns_none_for_freeform():
    from app.domains.telegram.reply_classifier import classify_keyword

    assert classify_keyword("budget is only 10k for the redesign") is None
