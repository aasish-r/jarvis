# Capture trackable things as tasks, never as one plan note

> **Status: superseded for capture semantics (2026-10-30) by
> [ADR-0053](0053-notes-are-items-comments-are-annotations.md).** The failure it
> records is real and its lesson stands — never one prose plan note, and
> commitments are tasks — but its policy "every idea/option is its own task,
> never a note" over-corrected: a candidate the user is *considering* is a Note
> item, a Comment annotates it, only commitments are tasks, and a conversation
> weighing candidates produces one decision task. The text below is kept as the
> history of why capture needed a model, not as current policy.

## Context

On 2026-10-29 a production Conversation about career security went wrong. The user
described three tracks, then four secondary-income ideas, and asked: *"create a set of
goals/notes/memories so that I can track all of this and then take it forward slowly …
and weigh the pros and cons of each idea"*. The Assistant created the missing goal, one
durable memory, one task ("Weigh pros and cons of the four side-income ideas") — and one
starred **Note** in a new list, whose body held the motivation, the three buckets and all
four ideas as prose. The user's report: *"The stuff here was not supposed to be put in a
note … any reasonable user would have expected a completely different set of items in a
list like 'Create content', 'Grow medicinal plants'."*

The note was not a rendering problem. It was the wrong object: a Note is the generic
reference-material primitive ([ADR-0027](0027-notes-subsume-ideas-state-in-tags.md)) —
it cannot be scheduled, done, deferred or moved around a board. The trackable primitive
is the Task, and the backlog/SOMEDAY zone is exactly where undecided items park
(`backend/app/domains/tasks/README.md`). Replaying the same conversation against
`main` on 2026-10-29 produced a different shape of the same mistake: six notes (one per
idea) and **zero tasks**. The model was following the user's noun ("notes"): nothing in
the model-facing prose said that a plan, an idea list, or anything to act on belongs in
the tasks domain, and `notes.add`'s description ("Save a note to a list") actively
invited it.

## Decision

**Put the capture policy in model-facing prose, not in a new noun.** `ASSISTANT_SYSTEM_PROMPT`
now says that a conversation producing ideas, options, or a multi-part plan captures each
distinct item as its own task with `tasks__create` — one call per item, linked to a goal
when one fits, left unscheduled so it sits in the backlog until the user chooses. It also
says never to put a list of actions, ideas or options into a note, and to translate a
"track this" / "make notes about this" ask into the objects that track it: a goal for each
outcome and a task for each action.

**Sharpen the two adjacent Capability descriptions.** `notes.add` is described as saving
reference material, explicitly not a plan or a list of ideas, with each idea becoming its
own task instead; `tasks.create` says that when the user lists several things to track it
takes one call per item. Both tools are core, so the prompt-coherence test keeps the new
prose honest.

**No new surface.** No capture Capability, no "list" noun, no note status field, no UI
change. The fix rides on the primitives the Assistant already calls; the user's items
appear where the product already tracks things (board/backlog cards, linked to goals).

## Rejected alternatives

- **A "capture items" / batch-create Capability.** A new tool would save model steps, but
  it is a second way to create a task next to `tasks.create`; the model can already emit
  several `tasks__create` calls in one step (the production turn emitted three writes in
  one step). "The product gets more powerful by making a few primitives do more" —
  [ADR-0027](0027-notes-subsume-ideas-state-in-tags.md) already rejected a parallel ideas
  domain for the same reason.
- **Give Notes a done/status field** (the user's follow-up question in the same session
  was "should notes be markable done / added to backlog?"). That is what a Task is; adding
  lifecycle state to Notes would recreate the rejected typed-status design of ADR-0027 and
  leave two trackable nouns.
- **Render the note as a checklist** or split it in the UI. The stored artifact is still
  a note; the user's items would remain unschedulable and undone-able, and the model would
  keep filing plans as prose.
- **Ask a clarifying question instead of capturing.** The user had already said "create …
  so that I can track all of this"; the ambiguity was in the object, not the intent, and
  the write is undoable.

## Consequences

- **The visible behavior change is the object type.** Replaying the same three-message
  conversation against the changed prompt produced 11 tasks (all unscheduled, each idea
  its own card, linked to the three goals) and one small reference note ("Criteria for
  choosing a side-income idea") instead of a plan note; the baseline produced 0 tasks and
  6 notes. A note is still correct for reference material the user asks to save — the
  policy narrows notes, it does not remove them.
- **Tool-surface growth is bounded and measured.** The two description edits add 130
  chars to the serialized visible catalog (65,898 of the 66,000-char budget pinned by
  `tests/test_tool_surface_budget.py`); the new prompt text is static prompt, not tool
  definitions, and names only core tools (`tasks__create`, `notes.add`) that
  `tests/test_assistant_prompt_coherence.py` already guarantees are offered on step one.
- **Pinned by a test.** `backend/tests/test_assistant_capture_policy.py` fails if the
  one-task-per-item rule, the no-plan-in-a-note rule, or either description's steering
  disappears.
- **No domain behavior changed.** No route, service, model or UI edit: only model guidance
  and its tests. Notes remain reference material and tasks remain the one trackable unit.
