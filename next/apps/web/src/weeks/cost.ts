// What a yes would cost on every weekend at once, so the weeks can show it while a block is held.
import * as days from "days";
import {
  type Day,
  type Item,
  iso,
  monday,
  num,
  plus,
  type Range,
  spanOf,
  tryYes,
  type Verdict,
  type Weeks,
} from "days";

/** About three months: enough to see a race or a shop opening coming, few enough to read at a glance. */
export const WEEKS = 12;

/** One weekend the held yes could go on, and what it would cost there. The weeks themselves are left out. */
export type Weekend = Omit<Verdict, "weeks"> & { from: Day; to: Day };

export function rangeFor(today: Day, weeks = WEEKS): Range {
  const from = iso(monday(num(today)));
  return { today, from, to: plus(from, weeks * 7 - 1) };
}

/** The yes on the weekend ending `sunday`: its own length if it has one, else Friday to Sunday. */
export function onWeekend(trying: Item, sunday: Day): Item {
  const span = spanOf(trying);
  const len = span ? num(span.to ?? span.from) - num(span.from) + 1 : 3;
  return { ...trying, when: { from: plus(sunday, 1 - len), to: sunday } };
}

/** The Saturday a weekend is known by. */
export const saturdayOf = (w: { to: Day }): Day => iso(monday(num(w.to)) + 5);

type Shared = (items: Item[], trying: Item, range: Range) => Weekend[];

/**
 * Every weekend's cost for one yes, by Saturday. Uses the days package's `everyWeekend` when it has one
 * (it works out each weekend on the weeks it touches, so it is quick enough to run on pick-up).
 */
export function everyWeekend(items: Item[], trying: Item, range: Range): Map<Day, Weekend> {
  const shared = (days as unknown as { everyWeekend?: Shared }).everyWeekend;
  const list: Weekend[] = shared
    ? shared(items, trying, range)
    : sundays(range, trying).map((sun) => {
        const t = onWeekend(trying, sun);
        const { weeks: _, ...v } = tryYes(items, t, range);
        const span = spanOf(t);
        return { ...v, from: span?.from ?? sun, to: sun };
      });
  return new Map(list.map((w) => [saturdayOf(w), w]));
}

function sundays(range: Range, trying: Item): Day[] {
  const span = spanOf(trying);
  const len = span ? num(span.to ?? span.from) - num(span.from) + 1 : 3;
  const first = Math.max(num(range.from), num(range.today));
  const out: Day[] = [];
  for (let sun = monday(first + len - 1) + 6; sun <= num(range.to); sun += 7)
    if (sun - len + 1 >= first) out.push(iso(sun));
  return out;
}

/**
 * While a block is held: the pieces each weekend would push (they lean) and the whole days it would land
 * right on (they close up). `base` is the weeks as they are, without the yes.
 */
export function quietCost(
  costs: Map<Day, Weekend>,
  base: Weeks,
  trying: Item,
): { lean: Map<string, Day>; closed: Map<string, Day> } {
  const lean = new Map<string, Day>();
  const closed = new Map<string, Day>();
  const want = trying.of ?? trying.id;
  const whole = base.pieces.filter((p) => p.item.hours == null && p.want !== want && p.state !== "lost");
  for (const [sat, w] of costs) {
    for (const p of [...w.moved, ...w.lost]) if (!lean.has(p.key)) lean.set(p.key, sat);
    for (const p of whole) if (p.from <= w.to && p.to >= w.from && !closed.has(p.key)) closed.set(p.key, sat);
  }
  return { lean, closed };
}

/** The full verdict for one weekend, with its weeks, for the weekend being shown. */
export const verdictFor = (items: Item[], w: Weekend, range: Range): Verdict => tryYes(items, w.trying, range);

/**
 * Something to buy with a price and no day (a scooter, a laptop): it waits in the tray with its price, and a tap
 * weighs it for money alone. It is never carried to a weekend. A bill, a pay or a balance is not one of these.
 */
export const isPurchase = (i: Item): boolean =>
  i.of == null && !i.have && i.when == null && i.hours === 0 && typeof i.amount === "number" && i.amount < 0;

/**
 * An item the person has just changed by hand. One that came from mail, a calendar or a file becomes theirs
 * (`said`) and keeps its `ref`, so reading the same mail again finds it and never overwrites the change.
 */
export function edited(item: Item): Item {
  const b = item.basis;
  if (!b || b.kind === "said") return item;
  return { ...item, basis: { ...b, kind: "said", born: b.kind } };
}
