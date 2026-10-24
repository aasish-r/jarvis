# One status, one gesture

## Context

The end-of-slot check-in (#208/#209) shipped a resolution sheet: one modal offering
`Done | Move | Dropped`, reached from a **Resolve** button on an ended block. It
duplicated actions the day surface already had — the block's tick, its time edit,
and its delete — and existed because those three gestures wrote planner state but
not a resolution record. That left two ways to resolve one item, a stored `missed`
guess from the auto-miss sweep that the tick refused to overwrite, and a modal that
interrupted the user to ask about something a gesture had already said.

## Decision

1. **The gesture that ends an item writes the record.** Tick = `done` (no reason).
   Cancel/drop = `cancelled` (reason optional; the eight reasons are suggestions,
   never a gate). A time edit is a plan edit: it records nothing, and the
   same-day/cross-day distinction is not a resolution.
2. **No resolution workflow.** Delete `ResolutionSheet`, the Resolve buttons and the
   deep-link wizard. The check-in push selects the day and highlights the item,
   where its tick and cancel controls already are.
3. **No machine guess.** The auto-miss sweep is removed. A planned block whose end
   has passed is displayed as missed/unanswered — derived, never stored. `missed`
   remains only on legacy rows, and the tick completes them.
4. **Moves are silent.** The web stops writing `moved` dispositions entirely. The
   API keeps `moved` + `destination` for the Android client; a move is a plan edit.
5. **Cancel always asks for an optional reason**, even when the item is in the past
   (the user may not open the app at the moment it missed). Recurring scope is
   chosen in the same popover.

## Consequences

- The day loop reads state + reasons from gestures. The disposition row survives as
  the annotation of a gesture (and for the Android client), not as a workflow the
  web surfaces.
- `missed` stays in the schema and API as a legacy value; remove it once the mobile
  client no longer reads it.
- The sweep and its correction path (`mark_missed_session_done`) become legacy; no
  new item is ever guessed.
- The focus check-in that the sheet's Done opened is gone; finishing a running focus
  session remains the check-in path.
- Analytics that counted sweep-guessed `missed`/`moved` change meaning: they now
  mean the user's own statements.

## Status

Accepted 2026-10-24. Applies to the web app and API; the Android client keeps its
existing contract (it still sends reasons and `moved`).
