"""Extraction-target diffing for journal entries.

``compute_extraction_targets`` decides which parts of an entry's current text
the extraction engine may read: the snapshot of already-extracted content plus
the current text, without any database access. Pure appends yield only the new
segment (the ``---`` separator noise is dropped); in-place edits yield the
changed lines; removed text is never a target. An empty result means there is
nothing to extract.
"""

import difflib

SEPARATOR = "---"


def _clean_segment(segment: str) -> str:
    """Strip whitespace and a leading ``---`` separator left over from appends."""
    lines = segment.strip().splitlines()
    if lines and lines[0].strip() == SEPARATOR:
        lines = lines[1:]
    return "\n".join(lines).strip()


def _split_segment(segment: str) -> list[str]:
    """Split one raw changed block into per-append targets.

    A ``replace`` opcode can cover both edited lines and an appended block, and
    ``append_entry`` separates appends with a bare ``---`` line, so every part
    between separators is its own target.
    """
    parts: list[str] = []
    current: list[str] = []
    for line in segment.splitlines():
        if line.strip() == SEPARATOR:
            parts.append("\n".join(current))
            current = []
        else:
            current.append(line)
    parts.append("\n".join(current))
    return [cleaned for cleaned in (_clean_segment(part) for part in parts) if cleaned]


def compute_extraction_targets(previously_extracted: str | None, current: str) -> list[str]:
    """Return the segments of ``current`` that have not been extracted yet."""
    if not current.strip():
        return []
    if previously_extracted is None or not previously_extracted.strip():
        return [current.strip()]
    if current == previously_extracted:
        return []
    if current.startswith(previously_extracted):
        return _split_segment(current[len(previously_extracted) :])

    old_lines = previously_extracted.splitlines()
    new_lines = current.splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    segments: list[str] = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag not in ("replace", "insert"):
            continue
        segments.extend(_split_segment("\n".join(new_lines[j1:j2])))
    return segments
