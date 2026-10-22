"""Extraction-target diffing for journal entries (#212).

``compute_extraction_targets`` is the pure seam that decides which parts of an
entry the extraction engine may read: never-extracted text is one whole target,
a pure append yields only the new segment, and an in-place edit yields only the
changed lines. Removed text is never a target.
"""

from app.domains.journal.diff import compute_extraction_targets


def test_never_extracted_text_is_one_whole_target():
    assert compute_extraction_targets(None, "Morning walk and a big lunch.") == [
        "Morning walk and a big lunch."
    ]


def test_empty_text_yields_no_targets():
    assert compute_extraction_targets(None, "") == []
    assert compute_extraction_targets("Notes.", "   ") == []


def test_unchanged_text_yields_no_targets():
    assert compute_extraction_targets("Same text.", "Same text.") == []


def test_pure_append_yields_only_the_new_segment():
    old = "Wrote the morning pages."
    new = old + "\n\n---\n\nWalked 5k in the evening."
    assert compute_extraction_targets(old, new) == ["Walked 5k in the evening."]


def test_append_of_only_separator_noise_yields_no_targets():
    assert compute_extraction_targets("Notes.", "Notes.\n\n---\n\n") == []
    assert compute_extraction_targets("Notes.", "Notes.\n") == []


def test_in_place_edit_targets_only_the_changed_line():
    old = "Line one.\nSlept 8 hours.\nLine three."
    new = "Line one.\nSlept 5 hours.\nLine three."
    assert compute_extraction_targets(old, new) == ["Slept 5 hours."]


def test_contiguous_changed_lines_form_one_segment():
    old = "A\nB\nC"
    new = "X\nY\nC"
    assert compute_extraction_targets(old, new) == ["X\nY"]


def test_removal_only_yields_no_targets():
    assert compute_extraction_targets("Keep.\nDrop me.", "Keep.") == []


def test_edit_and_append_yield_both_segments_in_order():
    old = "Morning: stretch.\nSlept 8 hours."
    new = "Morning: stretch.\nSlept 5 hours.\n\n---\n\nEvening: walk."
    assert compute_extraction_targets(old, new) == ["Slept 5 hours.", "Evening: walk."]
