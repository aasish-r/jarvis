# Two slot kinds: focus and meeting

## Context

A planner slot carried one of five `block_type` values: `focus`, `task`,
`break`, `personal`, `meeting`. The code did not treat them equally:

- `focus` and `task` were the **work** kind: the coaching day loop listed them,
  the end-of-slot check-in pushed for them, the focus trend and the
  plan-vs-reality overlay counted them, and feedback/resolution accepted them.
- `break`, `personal` and `meeting` were the **shape of the day**: none of those
  behaviours applied, by absence from every `in ("focus", "task")` rule.
- `task` was also the type the planner *wrote itself*: dragging a board task onto
  the grid and accepting a suggested plan both created `task` blocks.
- The product owner's own data had 209 `focus` blocks against 5 `task`, 5
  `meeting`, 4 `personal` and 1 `break`, and the titles showed the types were
  being chosen ad hoc ("Meeting" typed as `task`, "Lunch" as `break`, "Workout"
  as `personal`).

So the type picker offered five nouns for two behaviours, and a user had to
choose between a type that means "work I keep or drop" and three that mean "not
that" with no other distinction. The product rule is to make a few primitives do
more, never to add nouns.

## Decision

**`block_type ∈ {focus, meeting}`, and the kind is a behaviour, not content.**

1. **Focus** is work the day asks of you: it is a coaching day item, it gets the
   one end-of-slot check-in, and it is the only kind in focus trends and the
   plan-vs-reality overlay. This is exactly the old `focus`∪`task` set, so the
   removed `task` distinction was not a behaviour the product wanted.
2. **Meeting** is a fixed-time block that is the shape of the day, not work you
   keep or drop: no check-in, no day item, no trend or reality overlay. This is
   exactly the old `break`∪`personal`∪`meeting` set.
3. **Tasks attach to either kind.** The kind is not derived from the content.
   Board → grid drags and suggested-plan blocks now create `focus` blocks; a
   task block and a focus block were already the same day-loop item, so this
   keeps the semantics and deletes a noun. The Assistant's `planner.create_slot`
   advertises only `focus | meeting`.
4. **The check-in has one kind.** `task_checkin` is retired and `focus_checkin`
   is the only scheduled check-in; a pending `task_checkin` row from before this
   change is still cancelled on the next sync, so a resolved block cannot get a
   stale push.
5. **Stored rows are backfilled** in migration `2026_10_28_slot_types`:
   `task` → `focus` (same work behaviour) and `personal`/`break` → `meeting`
   (same shape-of-the-day behaviour). The distinction is not recoverable, so the
   downgrade is a no-op.
6. The frontend collapses its two equal five-item pickers into one two-item
   `BLOCK_TYPES` list, and the effort category is now always the value derived
   from the attached tasks (previously an edit only kept it for `task`).

## Consequences

- A scheduled task is a focus block: completing one opens the (skippable) focus
  check-in instead of resolving silently. That is the one user-visible behaviour
  change, and it matches the product's "one check-in per focus block" model.
- A planned `personal`/`break` block keeps its no-prompt behaviour by becoming a
  meeting; its title and times are untouched.
- Existing clients that still send or read the retired values get a `422` from
  the request schema / a failed read; there is no dual-write. The Android client
  never writes a slot type, and its handling of `task_checkin` and `type ==
  "task"` is left in place for cached payloads and for pending legacy pushes.
- `GET /device/today` still includes every slot; the phone no longer needs to
  hide `task` blocks from the calendar because none can be written.
