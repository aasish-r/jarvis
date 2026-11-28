"""The "Jarvis asked" line format (#549 T1).

The cases mirror ``frontend/src/__tests__/lib/journalAskedLines.test.ts`` one for
one, so the page and the server read the same plain text the same way.
"""

import pytest

from app.domains.journal.asked_lines import (
    ASKED_PREFIX,
    AskedExchange,
    append_asked_line,
    asked_exchanges,
    format_asked_line,
    is_asked_line,
    owner_lines,
    parse_asked_line,
)

QUESTION = '"Renew passport" has waited 55 days. Still want it?'
ENTRY = (
    "Ran 5k before lunch.\n"
    "\n"
    f"Jarvis asked: {QUESTION}\n"
    "Let it go, the trip is off.\n"
    "Maybe next year.\n"
    "\n"
    "Jarvis asked: How did you sleep?\n"
    "\n"
    "Long day."
)


def test_the_prefix_is_plain_text():
    assert ASKED_PREFIX == "Jarvis asked: "


def test_format_writes_one_marked_line():
    assert format_asked_line(QUESTION) == f"Jarvis asked: {QUESTION}"


def test_format_folds_newlines_and_runs_of_space():
    assert format_asked_line("  How did\n  you   sleep? ") == "Jarvis asked: How did you sleep?"


@pytest.mark.parametrize("question", ["", "   ", "\n"])
def test_format_rejects_an_empty_question(question):
    with pytest.raises(ValueError):
        format_asked_line(question)


@pytest.mark.parametrize(
    ("line", "question"),
    [
        (f"Jarvis asked: {QUESTION}", QUESTION),
        ("   Jarvis asked: How did you sleep?  ", "How did you sleep?"),
        ("Jarvis asked: ", None),
        ("jarvis asked: lower case is the owner's", None),
        ("I said Jarvis asked: nothing", None),
        ("Ran 5k before lunch.", None),
    ],
)
def test_parse_reads_only_marked_lines(line, question):
    assert parse_asked_line(line) == question
    assert is_asked_line(line) is (question is not None)


def test_a_formatted_line_parses_back_to_its_question():
    assert parse_asked_line(format_asked_line(QUESTION)) == QUESTION


def test_owner_lines_drop_asked_lines_and_blanks():
    assert owner_lines(ENTRY) == [
        "Ran 5k before lunch.",
        "Let it go, the trip is off.",
        "Maybe next year.",
        "Long day.",
    ]


def test_exchanges_pair_each_question_with_the_lines_beneath_it():
    assert asked_exchanges(ENTRY) == [
        AskedExchange(question=QUESTION, answer="Let it go, the trip is off.\nMaybe next year."),
        AskedExchange(question="How did you sleep?", answer=""),
    ]


def test_an_answer_stops_at_the_next_asked_line():
    text = "Jarvis asked: One?\nyes\nJarvis asked: Two?\nno"
    assert asked_exchanges(text) == [
        AskedExchange(question="One?", answer="yes"),
        AskedExchange(question="Two?", answer="no"),
    ]


def test_append_to_an_empty_entry_puts_the_cursor_beneath():
    text, cursor = append_asked_line("", QUESTION)
    assert text == f"Jarvis asked: {QUESTION}\n"
    assert cursor == len(text)


def test_append_after_text_leaves_one_blank_line():
    text, cursor = append_asked_line("Ran 5k before lunch.\n\n\n", "How did you sleep?")
    assert text == "Ran 5k before lunch.\n\nJarvis asked: How did you sleep?\n"
    assert cursor == len(text)


def test_append_accepts_the_accept_routes_already_formatted_line():
    text, _ = append_asked_line("", format_asked_line(QUESTION))
    assert text == f"Jarvis asked: {QUESTION}\n"
