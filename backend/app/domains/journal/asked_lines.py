"""The "Jarvis asked" line: how a Journal prompt lives inside plain entry text.

When the owner taps a Journal prompt, the page writes the question into the
entry as one line that starts with ``ASKED_PREFIX``, then the owner answers on
the lines beneath it. The entry is stored as plain text (``input_sources``), so
the marker *is* the format: no markup, no hidden ids, and it reads naturally in
an export or on Android::

    Ran 5k before lunch.

    Jarvis asked: "Renew passport" has waited 55 days. Still want it?
    Let it go, the trip is off.

Rules (mirrored exactly by ``frontend/src/lib/journalAskedLines.ts``; the two
test files pin the same cases):

- An asked line is a line whose text, after leading whitespace, starts with
  ``ASKED_PREFIX`` (case-sensitive) and has a non-empty question after it.
- ``format_asked_line`` folds the question onto one line (any run of whitespace,
  newlines included, becomes one space) so it can never swallow the answer.
- The **answer** to an asked line is the run of owner lines directly beneath it,
  up to the first blank line, the next asked line or the end of the entry.
- ``append_asked_line`` adds the line at the end of the entry, after one blank
  line when the entry has text, and returns the cursor offset of the empty line
  beneath it (where the owner answers).

Who uses it: the prompt accept route returns ``format_asked_line(question)``; the
journal reader passes only ``owner_lines`` to the Assistant as things the owner
said (an asked line is Jarvis's own question, never a target); the daily, weekly
and monthly reflections read ``asked_exchanges`` so they never quote a question
as the owner's words (AC18).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ASKED_PREFIX = "Jarvis asked: "

_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class AskedExchange:
    """One asked line and the owner's answer beneath it ("" when unanswered)."""

    question: str
    answer: str


def format_asked_line(question: str) -> str:
    """Return the single entry line that records ``question`` as Jarvis's."""
    folded = _WHITESPACE.sub(" ", question).strip()
    if not folded:
        raise ValueError("An asked line needs a question")
    return f"{ASKED_PREFIX}{folded}"


def parse_asked_line(line: str) -> str | None:
    """Return the question an asked line carries, or ``None`` for an owner line."""
    stripped = line.lstrip()
    if not stripped.startswith(ASKED_PREFIX):
        return None
    question = stripped[len(ASKED_PREFIX) :].strip()
    return question or None


def is_asked_line(line: str) -> bool:
    return parse_asked_line(line) is not None


def owner_lines(text: str) -> list[str]:
    """Every non-blank line the owner wrote, in order, without asked lines."""
    return [line for line in text.splitlines() if line.strip() and not is_asked_line(line)]


def asked_exchanges(text: str) -> list[AskedExchange]:
    """Every asked line in ``text``, in order, with the owner's answer beneath it."""
    lines = text.splitlines()
    exchanges: list[AskedExchange] = []
    for index, line in enumerate(lines):
        question = parse_asked_line(line)
        if question is None:
            continue
        answer: list[str] = []
        for following in lines[index + 1 :]:
            if not following.strip() or is_asked_line(following):
                break
            answer.append(following.strip())
        exchanges.append(AskedExchange(question=question, answer="\n".join(answer)))
    return exchanges


def append_asked_line(text: str, question: str) -> tuple[str, int]:
    """Append the asked line for ``question``; return the new text and the cursor.

    The cursor is the offset of the empty line under the asked line, so the
    owner's answer goes straight beneath it. ``question`` may also be a line the
    accept route already formatted; it is not marked twice.
    """
    line = format_asked_line(parse_asked_line(question) or question)
    body = text.rstrip()
    new_text = f"{body}\n\n{line}\n" if body else f"{line}\n"
    return new_text, len(new_text)


__all__ = [
    "ASKED_PREFIX",
    "AskedExchange",
    "append_asked_line",
    "asked_exchanges",
    "format_asked_line",
    "is_asked_line",
    "owner_lines",
    "parse_asked_line",
]
