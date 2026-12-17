// What the money says about one try. Pure arithmetic on what is known: no forecast, no odds.
import { iso, monthOf, num } from "./dates.ts";
import { occurrences, ruleOf, spanOf, wholeDay } from "./occur.ts";
import type { Day, Item, Money } from "./types.ts";

/** A balance older than this is not trusted to say what is there today. */
const FRESH_DAYS = 7;
/** How far past the payment to look for the next money coming in. */
const LOOK_AHEAD = 62;

/**
 * The day a try's money moves. Its own `pay` wins. A whole-day booking (a trip, a stay, a ticket) and a
 * price with no date are paid when the person says yes, which is today. Something that takes part of a
 * day, or no time at all (a bill), is paid on its day.
 */
export function payDayOf(trying: Item, today: Day): Day | null {
  if (typeof trying.amount !== "number" || trying.amount >= 0) return null;
  if (trying.pay) return trying.pay;
  const span = spanOf(trying);
  if (!span && trying.when) return null;
  if (!span || wholeDay(trying)) return today;
  return span.from;
}

interface Line {
  id: string;
  what: string;
  day: number;
  amount: number;
  kind: "in" | "out" | "try";
}

/** One thing a money verdict's figure is made of, with what it does to it. */
export interface MoneyPart {
  /** The item it comes from (the try's own id for the yes being weighed); "usual" for everyday spending. */
  id: string;
  title: string;
  /** balance: what an account held when read. in: money coming in. out: a bill or plan. try: the yes being
   *  weighed. usual: everyday spending at the low end of its usual range, for the days it counts. */
  kind: "balance" | "in" | "out" | "try" | "usual";
  /** The day it counts: the reading's day, the payment's day, or the last day usual spending is counted to. */
  day: Day;
  /** Whole rupees: plus adds, minus takes. */
  effect: number;
}

/** A money verdict with the parts its figure is made of. The parts' effects add up to `figure` exactly. */
export interface MoneySum {
  money: Money;
  /** What is left (`left`) for fine, tight and no-usual; how far below zero (`-short`) for short. */
  figure: number;
  parts: MoneyPart[];
}

/**
 * Walk the days from the balance to `end`, spending everyday money after the balance was read (the low end of the
 * usual week, counted whole rupees by the day), and paying each line on its day (spending before income, so the
 * walk never flatters). Returns the lowest point, where it was reached (its day and how many lines were paid by
 * then), and the first thing that took the money below zero ("" when everyday spending did).
 */
function walk(start: number, cut: number, end: number, have: number, lines: Line[], perWeek: number) {
  const usualTo = (d: number) => (d > cut ? Math.round(((d - cut) * perWeek) / 7) : 0);
  let paid = 0;
  let low = have;
  let lowDay = start;
  let lowLines = 0;
  let cross: { day: number; what: string } | null = have < 0 ? { day: start, what: "" } : null;
  let i = 0;
  // Each day's payments are counted against the everyday spending of the days before it, and that day's own
  // spending after them, so a payday's money arrives before its spending is counted.
  const mark = (d: number, what: string) => {
    const left = have + paid - usualTo(d);
    if (!cross && left < 0) cross = { day: what ? d + 1 : d, what };
    if (left < low) {
      low = left;
      lowDay = d;
      lowLines = i;
    }
  };
  for (let d = start; d <= end; d++) {
    for (; i < lines.length && (lines[i] as Line).day <= d; ) {
      const l = lines[i] as Line;
      paid += l.amount;
      i++;
      mark(d - 1, l.what);
    }
    mark(d, "");
  }
  return { low, lowDay, lowLines, cross: cross as { day: number; what: string } | null, usualTo };
}

/** What the money rests on before any one try: the readings, and every payment from them to `horizon`. */
interface Ground {
  readings: { day: number; amount: number; item: Item }[];
  cut: number;
  have: number;
  lines: Line[];
  lo: number;
  hi: number;
  usual: boolean;
}

function ground(items: Item[], today: Day, skip: string, horizon: number): Ground | null {
  const now = num(today);
  // The newest reading of each account, if it is recent enough to stand for today.
  const newest = new Map<string, { day: number; amount: number; item: Item }>();
  for (const i of items) {
    const on = spanOf(i);
    if (!i.have || typeof i.amount !== "number" || !on) continue;
    const day = num(on.from);
    if (day > now || now - day > FRESH_DAYS) continue;
    const key = i.basis?.ref ?? i.id;
    const seen = newest.get(key);
    if (!seen || day > seen.day) newest.set(key, { day, amount: i.amount, item: i });
  }
  if (!newest.size) return null;
  const readings = [...newest.values()];
  const cut = Math.min(...readings.map((r) => r.day));
  // Money already settled to move after the balance was read, in whole rupees so the parts add up exactly.
  const byId = new Map(items.map((i) => [i.id, i]));
  const lines: Line[] = [];
  for (const i of items) {
    if (!i.yes || i.have || i.id === skip || typeof i.amount !== "number") continue;
    const amount = Math.round(i.amount);
    const kind = amount > 0 ? "in" : "out";
    if (i.pay && !ruleOf(i)) {
      const d = num(i.pay);
      if (d > cut && d <= horizon) lines.push({ id: i.id, what: i.title, day: d, amount, kind });
      continue;
    }
    for (const o of occurrences(i, byId, cut + 1, horizon)) {
      if (o.s > cut) lines.push({ id: i.id, what: i.title, day: o.s, amount, kind });
    }
  }
  const usual = items.filter((i) => i.yes && Array.isArray(i.amount)).map((i) => i.amount as [number, number]);
  return {
    readings,
    cut,
    have: readings.reduce((s, r) => s + Math.round(r.amount), 0),
    lines,
    lo: usual.reduce((s, [a, b]) => s + Math.min(Math.abs(a), Math.abs(b)), 0),
    hi: usual.reduce((s, [a, b]) => s + Math.max(Math.abs(a), Math.abs(b)), 0),
    usual: usual.length > 0,
  };
}

/** The furthest day a try's money looks for the next money coming in. */
function horizonOf(trying: Item, today: Day): number {
  const pay = payDayOf(trying, today);
  const span = spanOf(trying);
  return Math.max(num(pay ?? today), num(today), span ? num(span.from) : 0) + LOOK_AHEAD;
}

/**
 * The money part of a try, with the parts its figure is made of. From the newest balance to the day before the
 * first money coming in after the try is paid. A dated try that starts after that day (a trip in a later month)
 * is looked at up to the day before the first money in after it starts, when the money coming in is known that
 * far; otherwise the verdict speaks for the month it is paid in, and says so (`month`, `until`).
 */
function reckon(g: Ground | null, today: Day, trying: Item): { money: Money; parts: MoneyPart[] } | null {
  const payDay = payDayOf(trying, today);
  if (!payDay || typeof trying.amount !== "number") return null;
  const pay = num(payDay);
  if (!g) return { money: { kind: "unseen", month: monthOf(pay) }, parts: [] };
  const span = spanOf(trying);
  const begins = span ? num(span.from) : null;
  const { cut, have, readings, lo, hi } = g;
  const horizon = horizonOf(trying, today);
  const lines: Line[] = [
    { id: trying.id, what: trying.title, day: Math.max(pay, cut), amount: Math.round(trying.amount), kind: "try" },
    ...g.lines.filter((l) => l.day <= horizon),
  ];
  lines.sort((x, y) => x.day - y.day || x.amount - y.amount);
  const income = lines.find((l) => l.amount > 0 && l.day > pay);
  if (!income) return { money: { kind: "unseen", month: monthOf(pay) }, parts: [] };
  let end = income.day - 1;
  let month = monthOf(pay);
  // A trip after that payday: up to the trip and its own payday, when money coming in is known past its start.
  if (begins !== null && begins > end) {
    const after = lines.find((l) => l.amount > 0 && l.day > begins);
    if (after) {
      end = after.day - 1;
      month = monthOf(begins);
    }
  }
  const inWindow = lines.filter((l) => l.day <= end);
  const left = have + inWindow.reduce((s, l) => s + l.amount, 0);
  const start = Math.min(cut, pay);

  const balanceParts = readings.map(
    (r): MoneyPart => ({
      id: r.item.id,
      title: r.item.title,
      kind: "balance",
      day: iso(r.day),
      effect: Math.round(r.amount),
    }),
  );
  const lineParts = (n: number) =>
    inWindow
      .slice(0, n)
      .map((l): MoneyPart => ({ id: l.id, title: l.what, kind: l.kind, day: iso(l.day), effect: l.amount }));

  const light = walk(start, cut, end, have, inWindow, lo);
  if (light.cross) {
    const usualPart = light.usualTo(light.lowDay);
    return {
      money: { kind: "short", short: -light.low, on: iso(light.cross.day), what: light.cross.what },
      parts: [
        ...balanceParts,
        ...lineParts(light.lowLines),
        ...(usualPart
          ? [
              {
                id: "usual",
                title: "Usual spending",
                kind: "usual" as const,
                day: iso(light.lowDay),
                effect: -usualPart,
              },
            ]
          : []),
      ],
    };
  }
  const parts = [...balanceParts, ...lineParts(inWindow.length)];
  const until = iso(end);
  if (!g.usual) return { money: { kind: "no-usual", month, left, until }, parts };
  const days = end - cut;
  const heavy = walk(start, cut, end, have, inWindow, hi);
  if (!heavy.cross) return { money: { kind: "fine", month, left, until }, parts };
  return {
    money: {
      kind: "tight",
      month,
      left,
      usual: [Math.round((lo * days) / 7), Math.round((hi * days) / 7)],
      until,
    },
    parts,
  };
}

const reckonOne = (items: Item[], today: Day, trying: Item) =>
  reckon(ground(items, today, trying.id, horizonOf(trying, today)), today, trying);

/**
 * What the money says about a try. Null when the try has no price. Everyday spending at the low end of its usual
 * range counts as the days pass, so "short" means the bills, the try and the lightest usual week still do not fit.
 */
export function moneyFor(items: Item[], today: Day, trying: Item): Money | null {
  return reckonOne(items, today, trying)?.money ?? null;
}

/** `moneyFor` for several tries of the same item (one per weekend), reading the money once. */
export function moneyForEach(items: Item[], today: Day, tries: Item[]): (Money | null)[] {
  const first = tries[0];
  if (!first) return [];
  const far = Math.max(...tries.map((t) => horizonOf(t, today)));
  const g = ground(items, today, first.id, far);
  return tries.map((t) => reckon(g, today, t)?.money ?? null);
}

/**
 * The verdict and exactly what its figure is made of: each balance read, each payment in and out in the window,
 * the try, and, when money runs short, everyday spending up to the lowest day. `figure` is the verdict's own figure
 * (`left`, or `-short`) and the parts' effects add up to it exactly. Null when there is no figure: no price, or
 * the money can't be seen.
 */
export function moneySum(items: Item[], today: Day, trying: Item): MoneySum | null {
  const r = reckonOne(items, today, trying);
  if (!r || r.money.kind === "unseen") return null;
  const m = r.money;
  const figure = m.kind === "short" ? -m.short : m.left;
  return { money: m, figure, parts: r.parts };
}
