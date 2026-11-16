"""A regression guard on the size of the per-step tool surface.

Every model step of every turn sends the whole visible Capability catalog as
function definitions (ADR-0041), and a turn may take up to five steps, so a
verbose description or schema is paid for many times per conversation. On
2026-10-26 the catalog serialized to 76,079 chars (~20.6k tokens) per step; the
surface-hardening pass (ADR-0042) cut it to 52,969 chars (~14.3k tokens) — a
30.4% reduction — by trimming prose and dropping pydantic's human-facing schema
documentation.

This test pins that win. A change that pushes the surface past the budget is not
forbidden, but it must be deliberate: trim elsewhere, or raise ``BUDGET_CHARS``
(and record why in the relevant ADR). The headroom is deliberately small so a
copy edit cannot slip in silently; if the measured surface sits just under the
budget, raise it with a recorded reason rather than leaving a false claim.
"""

import json

from app.ai.capabilities import build_default_registry

# Measured 2026-10-26 on branch refactor/tool-surface-hardening: 52,969 chars.
# +3% headroom ≈ 54,558, rounded to the number below.
#
# 2026-10-27 (ADR-0042 addendum): the quota cadence (#272, ADR-0045) added two
# real user gestures — log a quota completion and edit the series target/cadence.
# Measured with them: 55,962 chars (26.4% below the pre-hardening 76,079), so the
# budget and the promised floor moved together; the per-tool trimming win stands.
#
# 2026-10-27 (ADR-0042 addendum #2, schema correctness): the noise stripper was
# deleting the *property* named `title` from every schema that has one (leaving a
# dangling `required`), because it could not tell the property name from
# pydantic's `"title": "Title"` annotation. Fixing it restores the missing
# property schemas: measured 56,681 chars (+724), still 25.5% below the
# pre-hardening surface. Budget raised deliberately with the addendum.
#
# 2026-10-27 (#290 assistant memory, T2): four visible memory Capabilities
# (remember/list are core; update/forget are visible so the model can correct
# facts in conversation) add ~3.1k chars of real user-facing surface. Measured
# with them: 60,128 chars — 21.0% below the pre-hardening 76,079, so the
# ADR-0042 promise is restated as "at least a fifth below" and both guards move
# together. Budget raised deliberately with this comment.
#
# 2026-10-27 (ADR-0042 addendum #3): learnings had a full domain and page but no
# Assistant Capability, so "save it as a learning" became a note. Giving the
# domain its three capabilities (learnings.create/list/archive) adds 1,660 chars:
# measured 61,788 chars — 18.8% below the pre-hardening surface, after the
# memory surface above. The floor is restated as "at least 18% below" and both
# guards move together.
#
# 2026-10-28 (ADR-0042 addendum #4): #301 gives the Assistant the five reads the
# Journal/reflection half of the product was missing — journal.read,
# journal.search and reflections.daily/weekly/monthly. They add 2,686 chars of
# real user-facing surface (measured without them on the rebased main: 61,558
# chars / 75 visible tools; with them: 64,244 chars / 80 tools). That is 15.6%
# below the 76,079 pre-hardening surface, so the floor is restated as "at least
# 15% below" and carries the measured delta; the budget rises by the measured
# delta plus the same ~250-char headroom as before.
#
# 2026-10-28 (ADR-0042 addendum #5): #302 gives the Assistant the three remaining
# user-facing reads — suggestions.list (the pending bell's count plus items),
# progress.summary (the Progress week) and health.summary (owner-only open issues
# plus 30-day occurrences). They add 1,241 chars (suggestions.list 308,
# progress.summary 623, health.summary 304): measured 64,244 -> 65,485 chars.
# That is 13.9% below the 76,079 pre-hardening surface, so the floor moves to the
# measured delta ("at least 13.4% below") and the budget gains the same ~250-char
# headroom.
# 2026-10-28 (ADR-0042 addendum #6): #313 refines the duplicate policy (ADR-0039
# amendment) and the tasks.create description now tells the Assistant how to
# relay a completed same-intent match ("Repeat it" / "Create new", no extra
# confirmation). That one sentence adds 258 chars: measured 65,485 -> 65,743.
# That is 13.6% below the 76,079 pre-hardening surface, so the floor moves to
# "at least 13% below" and the budget gains the same ~250-char headroom.
#
# 2026-10-29 (ADR-0042 addendum #7): rail-native suggestion review gives the
# Assistant the chat half of the bell — suggestions.update (2,536), approve (600)
# and dismiss (502) — while the hidden restore costs the model nothing. The
# update tool repeats the tasks.create repeat-rule schema, which is the bulk of
# its cost; there is no cheaper typed shape that keeps the same rule vocabulary.
# Measured: 65,743 -> 69,381 chars / 83 -> 86 visible tools (+3,638). That is
# 8.8% below the 76,079 pre-hardening surface, so the floor is restated as
# "at least 8% below" and BUDGET_CHARS moves to 69,650 (269 chars of headroom),
# still the binding guard.
#
# 2026-10-30 (ADR-0042 addendum #8): ADR-0053 gives the Assistant the note
# comment surface — notes.comments (read) and notes.comment (write), plus the
# hidden notes.delete_comment undo, which costs the model nothing. Two visible
# tools, each a one-line description over a small resolution schema, plus the
# capture-v3 steering in notes.add and tasks.create. Measured 2026-10-30:
# 69,596 -> 71,198 chars / 86 -> 88 visible tools (+1,602). That is 6.4% below
# the 76,079 pre-hardening surface, so the floor is restated as "at least 5.9%
# below" and BUDGET_CHARS moves to 71,550 (352 chars of headroom), still the
# binding guard. No description was trimmed to dodge the number: resolving a
# note by id or title/list is the user gesture, and the two tools cost what one
# visible read and one visible write cost.
# 2026-10-30 (ADR-0042 addendum #9): #326 gives Money its Assistant surface —
# finance.summary, finance.list_transactions, finance.log_expense,
# finance.update_expense and finance.set_task_cost (the two hidden undo adapters
# cost the model nothing). These are the five real user gestures over a new
# top-level domain, so they are not optional prose; the schemas were trimmed to
# the shortest descriptions that keep amount units, My-share semantics and the
# clear-the-plan value unambiguous. Measured 2026-10-30: 71,198 -> 75,019 chars
# / 88 -> 93 visible tools (+3,821). That is still 1.4% below the 76,079
# pre-hardening surface, so the floor is restated as "at least 1% below".
#
# 2026-10-31 (T1 review remediation): the review fixes added the enum Literals,
# rupee-unit hints and the formatted-label outputs, then the prose was trimmed
# again; measured 71,198 -> 75,067 chars / 88 -> 93 visible tools (+3,869, 1.3%
# below pre-hardening). The binding guard is the 0.99 x 76,079 = 75,318 floor in
# `test_tool_surface_keeps_its_hardening_win`, not BUDGET_CHARS: this comment's
# budget is deliberately the looser secondary bound (383 chars of headroom).
#
# 2026-10-31 (ADR-0042 addendum #10): #335 lets a focus session carry its tasks
# from the start — `planner.start_focus` gains an optional `task_ids` (the one
# core gesture the incident needed) and its description says a running session
# takes the tasks instead of a second block; `planner.update_slot` and
# `planner.create_focus_session` are reworded so the user's words ("attach",
# "running focus session") reach the model's tool search and the model never
# invents a session length. The schema and prose were trimmed to the shortest
# form that keeps that guidance. Measured 2026-10-31 on
# `fix/focus-session-task-linking`: 75,196 -> 75,302 chars / 93 visible tools
# (+106; no tool added). That is still 1.02% below the 76,079 pre-hardening
# surface, so the floor stays "at least 1% below" (75,318) and BUDGET_CHARS
# stays at 75,450; the measured surface has 16 chars of floor headroom.
#
# 2026-11-16 (ADR-0042 addendum #11): #352's richer ledger gives the existing
# Money tools the fields the email ledger is built on — `finance.list_transactions`
# filters by `tag` and the `investment` type; `finance.log_expense` and
# `finance.update_expense` take `title`, `tags` and the type (`direction`,
# including `investment`; `place` is left to capture); `finance.summary`'s
# description names the month's invested/income/moved. No tool was added. The
# tag lists default to `[]` (no anyOf) and two descriptions were trimmed back.
# Measured 2026-11-16: 75,302 -> 75,913 chars / 93 visible tools (+611). That is
# 0.22% below the 76,079 pre-hardening surface, so the floor is restated as "no
# larger than the pre-hardening surface" (factor 1.0, 76,079 — 166 chars of
# headroom) and BUDGET_CHARS moves to 76,079 with it; both guards bind at one number.
#
# 2026-11-16 (family money): `family` joins the type enum on the three Money tools
# and `finance.log_expense` takes `flow` (default out; "in" when received). The
# update tool's `flow` is schema-hidden (setting family keeps the row's side; only
# its undo sends one) and "optional" was trimmed from log_expense's description to
# pay for the rest. Measured: 75,942 -> 76,074 chars / 93 visible tools (+132);
# 5 chars of headroom under the unchanged 76,079.
# 2026-11-16 (Money questions in the bell): answering a "Needs a look" row from the
# Conversation rides on `finance.update_expense` instead of a new tool — an
# optional `expense_id` (the open Pane's row), an `answer` label and the
# `counterparty` field — and the hidden `finance.restore_review` undo is off the
# surface. The prose of `finance.summary`, `finance.list_transactions`,
# `finance.log_expense` and `finance.update_expense` was trimmed to pay for it:
# measured 75,942 -> 76,078 chars, no tool added. Budget unchanged.
# 2026-11-16 (v0.3.11 merge of the two above): together they measured 76,219. Paid
# for by trimming finance.summary/log_expense/list_transactions prose and taking
# `account_id` off update_expense's model schema ("Which account paid?" is answered
# by its label; a model-invented id never moves a row): 76,075. Budget unchanged.
BUDGET_CHARS = 76_079

# The pre-hardening surface this budget must stay clearly below (ADR-0042).
PRE_HARDENING_CHARS = 76_079


def _serialized_surface() -> str:
    registry = build_default_registry()
    return json.dumps(registry.tool_definitions(), ensure_ascii=False)


def test_tool_surface_stays_inside_its_char_budget():
    serialized = _serialized_surface()

    assert len(serialized) <= BUDGET_CHARS, (
        f"the visible tool surface is {len(serialized)} chars, over the "
        f"{BUDGET_CHARS}-char budget recorded in ADR-0042's addenda. Trim "
        "descriptions/schema prose or raise the budget with a recorded reason."
    )


def test_tool_surface_keeps_its_hardening_win():
    # ADR-0042 promised a 30% reduction. Its addenda record the quota gestures
    # (+2.2k), the assistant-memory surface (+3.2k), the learnings surface
    # (+1.7k), the #301 Journal/reflection reads (+2.7k), the #302 bell/
    # Progress/health reads (+1.2k), the #313 completed-match sentence (+258),
    # the #320 suggestion-review writes (+3.6k), the ADR-0053 note-comment
    # tools (+1.6k), the #326 Money surface (+3.8k) and #335's focus-session
    # task links (+106), #352's richer-ledger fields (+611) and #359's holdings
    # clause on finance.summary (+29) and family money (+132), so the promise is
    # restated as "no larger than the pre-hardening surface". The measured
    # surface is 76,074, so this 1.0 floor (76,079) is 5 chars above it; any
    # further visible surface must trim equivalent prose elsewhere.
    serialized = _serialized_surface()

    assert len(serialized) <= PRE_HARDENING_CHARS, (
        f"the visible tool surface is {len(serialized)} chars, which is not the "
        "documented reduction below the pre-hardening surface"
    )


def test_tool_schemas_keep_a_property_named_title_but_drop_its_annotation():
    """A real `title` argument survives; pydantic's human-facing titles do not.

    Regression for the pre-fix stripper: it deleted the *property* named `title`
    at every nesting level too, so `tasks.create` required a field its schema no
    longer described (ADR-0042 addendum #2).
    """
    tool = build_default_registry().get("tasks.create").tool_definition()
    parameters = tool["function"]["parameters"]

    assert "title" in parameters["properties"]
    assert "title" in parameters["required"]
    assert parameters["properties"]["title"]["description"] == "Short task title."

    # The noise trim still works: no annotation key named `title` with a string
    # value anywhere in the serialized surface (only property names remain).
    serialized = _serialized_surface()
    assert '"title": "' not in serialized
