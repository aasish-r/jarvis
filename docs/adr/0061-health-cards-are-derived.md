# Health cards are derived views; goals say what they measure

Status: accepted (#555).

## Context

Health was three pages: Physical (`/fitness`, with its own capture box), Mental
(focus and screen time) and the Wholistic Health View (conditions, episodes,
visit briefs, sharing, cycle). #555 merges them into one Health page, made of one
card shape for everything the owner tracks. The owner ruled out a setup flow, a
widget gallery and new primitives, and asked that goals decide what Health leads
with.

## Decision

- **A Health card is computed on every read** from the data it shows
  (`GET /api/health/page`, `backend/app/health_page/`). There is no card
  table. The read model lives outside `app/domains` because it composes several
  domains; inside `health` it would join the documented import cycles into one. A card exists when its data does; builders in `page/registry.py` each
  own one family of cards; `page/assemble.py` orders them.
- **The only stored state is the viewer's arrangement**: Pin to top / Hide per
  record, and the day each Health tip was last shown, as JSON on
  `UserSettings.health_page`. Keys are stable card keys (`weight`, `food`,
  `sleep`, `activity`, `cycle`, `condition:<id>`).
- **A goal names what it measures** (`Goal.measure`: `weight | sleep | steps |
  workouts | kcal`). A goal with a measure decorates that card (target line,
  progress, pace, its Habits), ranks it first after pinned cards, and its current
  value is derived from the data rather than typed. Goals with no measure behave
  as before.
- **Sharing does not widen.** A shared viewer sees condition cards, and the Cycle
  card only with period access; Weight, Food, Sleep and Steps & workouts stay
  owner-only (owner decision on the #555 plan).
- **Writing stays in the Conversation.** The page has no capture box; Pin/Hide
  and the existing row Edit/Delete are its only writes.

## Consequences

- No migration is needed to add a new kind of card (loop 2's Blood work and
  Documents, loop 3's Medicines): a new builder module and a key.
- Ordering and sentences are server-side, so the web page and any later client
  agree.
- A card can't be "configured"; anything a person wants to change about it is
  said to Jarvis or done by acting on the card.
