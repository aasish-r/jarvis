# Memory loads by domain

Status: accepted (#552). Supersedes the per-turn digest of
[ADR-0048](0048-assistant-memory-is-a-thin-fact-record.md); the rest of ADR-0048
(one thin record, capabilities on the trust spine, facts are knowledge) stands.

## Context

ADR-0048 injected up to 20 facts into every turn, after the clock. That cost tokens
on every model step, missed the prompt cache (the digest sat after the one line that
changes every turn) and did not scale: "no meetings before 10" was in front of the
model while it logged a ticket. Guidelines and Learnings held more of what Jarvis
knows about the owner, each with its own page, noun and tools. #552 folds them into
Memory, so Memory needs a way to decide **when** a memory reaches the model.

## Decision

**A memory has a `domain`** (shown as "Used when"):

| Domain | When the model sees it |
| --- | --- |
| `everywhere` | Every turn, in the system prompt **before** the clock. Hard limit `EVERYWHERE_LIMIT = 8`. |
| `planning` | Attached to the first result of a Planning-tagged capability in a turn. |
| `money` | Attached to the first result of a Money-tagged capability. |
| `health` | Attached to the first result of a Health-tagged capability. |
| `food` | Attached to the first result of a Food-tagged capability. |
| `looked_up` | Never loaded; found only by a plain word search. |

The field is `domain`, not `scope`, because `private_scope` already exists.

**Loading is two seams, both deterministic.**

- `turn_context.build` renders the Everywhere memories (oldest first, at most 8) as one
  block. Nothing in it depends on the clock: a schedule renders as weekdays and time
  ("Tue, Fri at 10:00"), never as a next date. `assistant._system_prompt_for` places
  it, with the private-fact block, between the static policy and the clock, so two
  turns with no memory change share the whole prefix up to the clock and it caches.
  Per-turn state (the open review Pane) stays after the clock.
- `Capability.memory_domain` tags a capability with a domain, or with a function of
  its validated params that returns a domain or `None` (a task write that schedules a
  time is Planning; one that only adds to a list is not). `assistant.run_loop`
  attaches that domain's active memories to the first successful result of a tagged
  call in a turn, under `memory_context: {note, domain, items}`, once per domain per
  turn (a second tagged call carries nothing, even if the first found none). The note
  says the memories are context, not permission: mention a conflicting rule once,
  then do what the owner asked.

**The cap is enforced on write.** `service.remember` and `service.update_memory`
raise `EverywhereFull` (a `ValueError` carrying `current`, the eight memories) rather
than write a ninth Everywhere memory, so the caller can ask the owner which one moves.
The read also never returns more than 8.

**`kind` sits beside `category`, it does not replace it (yet).** `kind`
(`fact | preference | rule | lesson | private`) is the display label new code reads.
`category` stays because private facts key on it (`category = 'private'` is in two
CHECKs and the partial unique index) and the money-value writer and `memory.list`
groups still read it. A row whose writer names no domain or kind gets them from its
category (`models.default_domain` / `default_kind`), so those writers work unchanged.
Replacing `category` outright would have meant rewriting the private-fact
constraints and every reader in this wave; dropping it is a follow-up once nothing
reads it.

**`source_quote`** keeps the owner's own words a memory came from (chat, journal,
block feedback). `MemorySchedule.time` is optional: weekdays alone are valid, so a
Monday-to-Friday rule needs no time.

**Search is plain words.** `service.search_memories` matches query words (three or
more letters, or digits, minus common words) as case-insensitive substrings of the
text and quote of active, non-private memories, ranked by words matched then
recency. No embeddings.

**Migration** (`2026_12_01_scoped_memory`, fixed mapping, no model): `money` ->
money, `schedule` -> planning, each owner's newest 8 active `preference` rows ->
everywhere and the rest looked_up, `person` / `home` / `other` / `private` ->
looked_up. Kinds: preference -> preference, private -> private, the rest fact.
The downgrade drops the columns and clears any schedule without a time.

## Alternatives rejected

- **Keep the digest and trim it.** Still pays per step and per turn, still misses the
  cache, and still puts irrelevant rules in front of the model.
- **Retrieve by embedding similarity.** More moving parts, non-deterministic prompts,
  and the domain of a memory is already known when it is written.
- **Inject domain memories into the system prompt when a tool loads.** Would change
  the prompt mid-turn and break the cached prefix; the tool result is where the model
  already reads that domain's data.
- **No cap on Everywhere.** The block would grow back into the digest.

## Consequences

- A capability gains memory awareness by setting one field; it never formats memories
  itself.
- A Looked up memory reaches the model only through a search, so the model must call
  it; the Assistant's `memory.search` capability is a later task of #552.
- The journal reader runs the same loop, so its tool results carry domain memories
  too; it still passes the Everywhere block after its clock (it is one call per read,
  so caching matters less there).
