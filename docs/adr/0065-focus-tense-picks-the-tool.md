# Focus: the tense picks the tool

## Context

The owner reports focus in chat in three tenses: going on now ("Start a work
focus session"), already over ("I just finished a 30 min focus session on
this", "Add a 30 min focus session ending now", "Worked on Jarvis for 45 mins
from 10:15"), and later ("Add a focus slot from 3 to 5pm").

Four tools overlapped on those intents. `planner.start_focus` started a session
now. `planner.create_focus_session` was three-way: a window that had ended was
recorded `done`, a window that had begun **or a bare duration** started the
running session, and a later window was `planned`. `planner.create_slot` planned
a slot, but a one-off focus slot starting within two minutes of now quietly
became the running session. `planner.complete_slot` ticked a planned block.

The production snapshot (2026-09-13 to 2026-12-16) holds 20 asks that report
finished focus. Only 4 reached `create_focus_session` cleanly. 13 went through
`create_slot`, 8 of them as two writes (`create_slot` then `complete_slot`), and
in 2 the model's own arithmetic put the window an hour off. One was refused
("I have no tool to create a slot at a specific past time"). Two started a new
running session, the worst one on 2026-12-15: "Focused for 30mins on Jarvis
privacy" became a session running 16:43–17:13. The owner then said "I already
finished it now", "Started 30mins back" and "4:15 to 4:45 is the focus session",
and the Assistant kept restarting or asking until the owner fixed it with Undo
taps. On 2026-11-17, "I focused 1 hour on work" got "when did it start?".

The causes were structural, not wording:

1. **The logging tool was never offered.** `create_focus_session` was not core,
   and the prompt-coherence rule (core prose may only name core tools) meant no
   core description or prompt line could point at it. In a turn the model saw
   `start_focus`, `create_slot` and `complete_slot`, so it used them.
2. **A bare duration meant "start now".** That is the opposite of how people
   report finished work ("I did 30 mins"). The prompt line "never invent a
   focus-session length or time window" made the model ask for a start rather
   than assume the session ended now.
3. **`start_focus` could not say what the session was.** It had no title or
   life area. "Start a work focus session", the most frequent focus ask in
   production, was answered "I can't tag focus sessions as work". It also
   could not start from an earlier time ("Start a focus session from 11:45",
   asked 4 times).

## Decision

**One tool per tense, and the backend's rules for each tense are unambiguous.**

| Tense | Example | Tool | Result |
| --- | --- | --- | --- |
| Going on now | "start a work focus session", "focus for 25 min", "started at 11:45, still going" | `planner.start_focus` | the one `in_progress` block |
| Already over | "just finished 30 mins on this", "focused 1 hour on work", "worked 45 mins from 10:15", "stop" | `planner.finish_focus` | a `done` block |
| Later | "focus 3–5pm tomorrow" | `planner.create_slot` | a `planned` block |

1. **`planner.finish_focus` records any focus that is over.** With no times it
   ends the running session now, as before (the chip's Finish uses this path).
   With `duration_minutes` and/or `starts_at`/`ends_at` it records the finished
   focus (`log_focus_session`): a length alone ended now, a start alone ran
   until now, a start or end with a length is as given, and two times are as
   given. The result is always `done`. A window that ends after now (more than
   2 minutes, `_FOCUS_NOW_TOLERANCE`) is refused with a message naming
   `start_focus` or `create_slot`. The recorded session opens the same check-in
   as a finished one.
2. **Focus never overlaps itself, but only the same focus merges.** An
   existing block is the reported session only when it is plausibly the same
   focus. The threshold is `_SAME_FOCUS_SHARE`, one half.
   - A **running** session that covers at least half of the reported window
     is that session: a forgotten timer, or one started a little late. It is
     closed as the stated window, takes the given title and life area, and gets
     the given tasks added. The summary says so, and Undo restores it exactly.
   - A running session that covers less is different focus, for example one
     started at 14:38 when the user says at 14:40 "I just finished a 30 min
     session". It keeps running untouched, and the record ends where the
     running session began (14:10–14:38), so the two never overlap. This
     shortens the user's stated length by the overlap, which is at most half
     the window. A record that overlaps the live session would count those
     minutes twice. The summary says a different session is still running.
   - If no running session matched, a **planned** focus slot is the session
     when the two share at least half of the reported time *and* at least half
     of the slot. Half of the reported time means the log is not a sliver
     beside the plan ("worked 30 mins from 9:00" shares 5 minutes with a
     09:25–11:00 "Deep work" and must not shrink and complete it). Half of the
     slot means most of what was planned was done (30 minutes inside a 3-hour
     plan is not that plan). Among matches, the largest overlap wins; a tie
     goes to the earlier start, and meetings never match. The slot is retimed
     to the stated window and keeps its own title unless one is given. The
     given tasks are added, and it is marked done through the ordinary tick
     (`complete_slot`), so its witness, momentum and check-in cancellation are
     exactly a tick's. Other slots stay untouched. The summary names the
     completed slot, and Undo restores it exactly (times, status, tasks).
   - Otherwise a new `done` block is created.
   - **A `block_id` names the session outright, with no matching.** A running
     block is closed as the window, a planned focus slot is completed as it,
     and anything else (a meeting, a done slot, an unknown id) is refused.
   - **Nothing is written before every check passes** (window, named block,
     goal, and on the no-times path that the block is a running focus
     session). A capability error does not roll back the turn, so a refused
     call must not leave a rename behind.
3. **`planner.start_focus` takes `title`, `life_area` and `started_at`.** An
   earlier start is allowed (up to 24 hours back). A later start is refused
   (it is a plan), and so is a start plus length that has already run out
   (that is finished focus). A session already running keeps its own start,
   end, title and life area; only tasks are added.
4. **`planner.create_slot` only plans.** The safety net that turned a focus
   slot starting now into the running session (`start_focus_slot_if_now`) is
   removed. It was a hidden second "start now" path, and the day Pane's
   drag-create uses the same capability, so a drag at the current time started
   a session. No guard was added in its place, for the same reason: the Pane
   creates past and current slots on purpose.
5. **`planner.create_focus_session` is retired.** Its abilities now live on
   `finish_focus` (recording) and `create_slot` (planning). The core stays at
   18 tools, one fewer tool exists overall, and the core grows only by the new
   fields (about 1,000 chars; `CORE_BUDGET_CHARS` raised to 21,400 with this
   evidence, ADR-0043 addendum).
6. **The prompt states the tense rule** with examples from the evidence, and
   tells the model to carry what the session is on ("this", a task, a project)
   as `task_ids` or `title`, and work/personal as `life_area`.

## Alternatives rejected

- **A separate core `planner.log_focus`** (the first design). It adds a core
  tool whose job overlaps `finish_focus` in the exact case that caused the
  incident. With a running session, "I just finished it" would have two right
  answers, and the model would have to choose between them. The owner's own
  phrase starts with "I just finished", which already names `finish_focus`.
- **Guard `create_slot` against past or current focus windows.** The day Pane's
  drag-create calls the same capability and has no way to say it is not the
  model, so a guard would refuse real drags.
- **Keep the bare-duration "start now" rule and fix only the descriptions.**
  The backend would still turn "I did 30 mins" into a running session whenever
  the model picked that path. The rule itself was wrong.

## Consequences

- `planner.finish_focus` without times behaves exactly as before. The web chip
  and the device Finish route are unchanged. `POST /focus-sessions/start` takes
  no body and keeps its defaults.
- The tool-selection seed gained the two most frequent logging phrasings
  (`ts-52`, `ts-53`), and `ts-15` became "Start a work focus session".
- A planned focus slot that overlapped a logged window used to stay planned
  beside the record. It is now the session (point 2). A later partial
  overlap of a second slot leaves that slot as planned, so it still gets its
  own check-in.
