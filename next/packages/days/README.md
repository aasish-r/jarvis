# days

What a yes moves, what loses its place, and what the money says. Pure code: no clock, no network, no model. Same input, same answer, and nothing is written while trying.

| Call                                        | What it does                                                                                             |
| ------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `layOut(items, range, trying?)`             | Every settled item on the days in `range`, with what already moved or lost its place                     |
| `tryYes(items, trying, range)`              | The cost of one yes: `moved`, `lost`, `weeks.clash`, `squeezed`, `givesUp`, `gains`, `money`, `headline` |
| `accept(items, verdict)`                    | The new list with the try kept. Undo is the old list, which is never changed                             |
| `everyWeekend(items, trying, range, days?)` | The same answer for every weekend at once, fast enough to run while a finger drags                       |
| `roomIn(items, range)`                      | Open days per week for each times-a-week rhythm                                                          |
| `moneyFor(items, today, trying)`            | The money part alone                                                                                     |
| `merge(items, incoming)`                    | Items from mail, files or a calendar, without doubling                                                   |
| `sample(today)`                             | Meera's invented weeks for the first screen                                                              |

## The rules

**Days.** A whole-day item (no `hours`) takes the day. A part-day item takes its hours; a day holds about 10 hours of plans (`DAY_HOURS`). An item with `hours: 0` takes no time (a bill).

**What gives way.**

1. A part-day piece under another want's whole day gives way. The past stays as it was.
2. A try that pushes a day past 10 hours is a collision too. Pieces of the want whose date is furthest away give way first, until the day fits.
3. A piece marked `flex` moves to the nearest day of its own Monday-to-Sunday week that is not past, not covered, has no other piece of its want, and has room for its hours. Earlier wins a tie. A Sunday piece never moves to the next Monday, on purpose: a week is the unit a rhythm repeats in, and crossing it would double one week and empty the next.
4. Otherwise it loses its place.
5. When pieces compete for the same open day, the want whose date is nearest chooses first.

**Clash.** A dated try on another want's whole day is a clash: the headline names it, and that whole day stays. A part-day try there gives way like any piece, so keeping it shows what was tried.

**Times a week** (`rule.n`). No dated pieces, so nothing moves for them. When a try leaves a week with fewer open days than `n`, the verdict says so in `squeezed`.

**A want's date is a try too.** Trying an item whose id already exists compares against the weeks without it, and reports the pieces of its want that no longer happen (`givesUp`) or now do (`gains`): a shop opening two weeks earlier gives up two Saturdays of shop hours.

**Money.** Only when the try has a price.

- When it is paid: the item's own `pay` day. Otherwise a whole-day booking (a trip, a stay, a ticket) or a price with no date is paid **today**, because real bookings are paid when made. A part-day plan or a bill is paid on its day. `verdict.pays` carries the day and `accept` writes it into the item, so the money stays where it was tried.
- The window runs from the newest balance (at most 7 days old, the newest reading per account) to the day before the next money coming in after the payment. Bills dated after the reading count, even if they fall before today.
- Everyday spending counts as the days pass. **Short**: the bills, the try and the low end of usual spending take the money below zero; `what` names the first thing that would not clear, or is empty when everyday spending runs it out. **Tight**: the low end fits, the high end does not. **Fine**: even the high end fits. **No-usual**: nothing is known about everyday spending. **Unseen**: no recent balance or no money coming in, so Jarvis says it can't see that month. `wont-hold` is no longer produced; short covers it.

**A price with no day** (a scooter, a laptop) can be tried for money alone: `tryYes` with `when: null`. It is paid today unless it has its own `pay`, moves nothing, and its headline is what the money says in plain words: "Paid today, it fits, even with your usual spending.", "Paid today, it fits only if spending stays light.", "Paid today, it clears; your usual spending isn’t known.", "Paid today: I can’t see December’s money yet.", or the usual "Too soon." line.

**Headlines.** One line, at most 60 characters (`HEADLINE_MAX`). No verb agrees with a title, so singular and plural titles both read right: "It fits. Long run on Wednesday; no place for Shop hours." Never a score, odds or "free": an empty day is "Nothing I know of".

**Merge.** Items match on `basis.ref`. An item with no basis or a basis of kind `said` is the person's own and is never overwritten, so a screen that lets someone edit an imported item should set its basis kind to `said` and keep the ref. An older reading never replaces a newer one, so a balance is always the newest reading; give balances one ref per account. A rhythm keeps the days the person already moved or skipped.

## Known limits

- A part-day item spanning several days is treated as one piece on its first day when it has to move.
- A try that re-tries an already-kept, already-paid booking counts its price again.
- A rhythm with a price (a monthly class fee) shows no money when tried.
- A dated booking is paid today, so a January weekend's money is December's (`money.month` and `verdict.pays` say so). The headline speaks of the days only; the screen's money line has to say the money leaves today, or "I can’t see December’s money yet" reads oddly under a January trip.
- The 10-hour day is a rough guess for everyone; it is not learned per person.

`npx vitest run packages/days` runs the worked examples and the random-week property tests.
