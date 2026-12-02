"""Cross-lane contract: backend effect tokens vs the client's reconciliation map.

The backend owns the closed token set (``EffectResource`` in
``backend/app/core/effects.py``); the frontend owns what each token invalidates
(``EFFECT_RESOURCES`` in ``frontend/src/lib/effects.ts``). The frontend test
(``frontend/src/__tests__/lib/effectResourcesContract.test.ts``) source-parses
the Python enum, but it only runs in the frontend lane; a backend-only token
addition would therefore pass both lanes and leave the UI silently stale.

This test is the backend-lane mirror: it reads the TypeScript source off disk
and regex-parses the exported object literals, the same way the frontend test
parses the enum. It is deliberately dependency-free (stdlib only) and proves
both directions: every backend token is mapped or explicitly deferred, and
every client key is a real backend token (or the one documented client-only
resource).
"""

from __future__ import annotations

import re
from pathlib import Path

from app.core.effects import EffectResource

REPO_ROOT = Path(__file__).resolve().parents[2]
EFFECTS_TS = REPO_ROOT / "frontend" / "src" / "lib" / "effects.ts"

_KEY_RE = re.compile(r"[A-Za-z_]\w*")


def _source() -> str:
    if not EFFECTS_TS.is_file():
        raise AssertionError(f"frontend effects module not found at {EFFECTS_TS}")
    return EFFECTS_TS.read_text(encoding="utf8")


def _masked(text: str) -> str:
    """``text`` with string/comment contents blanked (newlines kept).

    Scanning braces and top-level keys must not trip over a brace or colon that
    only exists inside a quoted value or a comment; masking keeps every index
    aligned with the original so slices still read the real text.
    """
    masked = list(text)
    length = len(text)
    index = 0
    while index < length:
        char = text[index]
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            end = text.find("\n", index)
            end = length if end == -1 else end
        elif char == "/" and index + 1 < length and text[index + 1] == "*":
            end = text.find("*/", index + 2)
            end = length if end == -1 else end + 2
        elif char in "\"'`":
            quote = char
            end = index + 1
            while end < length:
                if text[end] == "\\":
                    end += 2
                elif text[end] == quote:
                    end += 1
                    break
                else:
                    end += 1
        else:
            index += 1
            continue
        for position in range(index, end):
            if masked[position] != "\n":
                masked[position] = " "
        index = end
    return "".join(masked)


def _object_body(source: str, name: str) -> str:
    """The body of ``export const <name> = { ... }``, brace-matched on code only."""
    marker = f"export const {name} = {{"
    start = source.find(marker)
    if start == -1:
        raise AssertionError(f"{name} not found in {EFFECTS_TS}")
    masked = _masked(source)
    open_index = start + len(marker) - 1
    depth = 0
    for index in range(open_index, len(masked)):
        if masked[index] == "{":
            depth += 1
        elif masked[index] == "}":
            depth -= 1
            if depth == 0:
                return source[open_index + 1 : index]
    raise AssertionError(f"{name} object literal in {EFFECTS_TS} is not brace-balanced")


def _object_entries(source: str, name: str) -> dict[str, str]:
    """Top-level key -> first double-quoted string in its value ("" if none).

    Keys are top-level object properties matched at any indentation, so
    reformatting the client map cannot silently empty these maps. A missing
    export still fails loudly, naming the file.
    """
    body = _object_body(source, name)
    masked = _masked(body)
    starts: list[tuple[int, str]] = []
    depth = 0
    expect_key = True
    index = 0
    while index < len(masked):
        char = masked[index]
        if char in "{([":
            depth += 1
        elif char in "})]":
            depth -= 1
        elif depth == 0 and char == ",":
            expect_key = True
        elif depth == 0 and char == ":":
            expect_key = False
        elif depth == 0 and expect_key and (char.isalpha() or char == "_"):
            key = _KEY_RE.match(masked, index)
            if key is not None:
                colon = key.end()
                while colon < len(masked) and masked[colon] in " \t\n\r":
                    colon += 1
                if colon < len(masked) and masked[colon] == ":":
                    starts.append((colon + 1, key.group(0)))
                    expect_key = False
                    index = colon + 1
                    continue
        index += 1
    if not starts:
        raise AssertionError(f"no keys parsed from {name} in {EFFECTS_TS}")
    entries: dict[str, str] = {}
    for offset, (value_start, key) in enumerate(starts):
        value_end = starts[offset + 1][0] if offset + 1 < len(starts) else len(body)
        reason = re.search(r'"([^"]*)"', body[value_start:value_end])
        entries[key] = reason.group(1) if reason else ""
    return entries


SOURCE = _source()

BACKEND_TOKENS = [resource.value for resource in EffectResource]
MAPPED = _object_entries(SOURCE, "EFFECT_RESOURCES")
UNMAPPED = _object_entries(SOURCE, "UNMAPPED_EFFECT_RESOURCES")
CLIENT_ONLY = _object_entries(SOURCE, "CLIENT_ONLY_EFFECT_RESOURCES")


def test_parses_the_exported_client_maps():
    assert {"dayPlan", "tasks", "coaching"} <= set(MAPPED)
    # `sleep` is mapped since the Health page reads it (#555).
    assert {"comments", "events", "timetable"} <= set(UNMAPPED)
    assert "sleep" in MAPPED
    assert set(CLIENT_ONLY) == {"conversation"}


def test_every_backend_token_is_mapped_or_explicitly_deferred():
    for token in BACKEND_TOKENS:
        mapped = token in MAPPED
        deferred = token in UNMAPPED
        assert mapped != deferred, (
            f"{token!r} must be mapped in EFFECT_RESOURCES or listed in "
            "UNMAPPED_EFFECT_RESOURCES (exactly one)"
        )


def test_every_unmapped_token_is_a_real_backend_token_with_a_reason():
    for token, reason in UNMAPPED.items():
        assert token in BACKEND_TOKENS, f"{token!r} is not a backend token"
        assert reason.strip(), f"{token!r} needs a reason"
        assert token not in MAPPED, f"{token!r} cannot be both mapped and unmapped"


def test_every_mapped_token_is_a_backend_token_or_documented_client_only():
    for token in MAPPED:
        assert token in BACKEND_TOKENS or token in CLIENT_ONLY, (
            f"{token!r} is mapped but neither a backend token nor client-only"
        )


def test_client_only_resources_are_documented_and_never_backend_tokens():
    for token, reason in CLIENT_ONLY.items():
        assert reason.strip(), f"{token!r} needs a reason"
        assert token in MAPPED, f"{token!r} must be mapped"
        assert token not in BACKEND_TOKENS, f"{token!r} must not be a backend token"


def test_every_backend_token_is_accounted_for_exactly_once():
    backend = set(BACKEND_TOKENS)
    accounted = (set(MAPPED) & backend) | set(UNMAPPED)
    assert accounted == backend, (
        f"backend tokens missing from the client: {sorted(backend - accounted)}; "
        f"client keys with no backend token: {sorted(accounted - backend)}"
    )
    assert len(MAPPED) + len(UNMAPPED) == len(BACKEND_TOKENS) + len(CLIENT_ONLY)
