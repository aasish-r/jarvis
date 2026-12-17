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
  what: string;
  day: number;
  amount: number;
}

/**
 * Walk the days from the balance to `end`, spending `daily` each day after the balance was read, and
 * paying each line on its day (spending before income, so the walk never flatters). Returns the lowest
 * point and the first thing that took the money below zero ("" when everyday spending did).
 */
function walk(start: number, cut: number, end: number, have: number, lines: Line[], daily: number) {
  let left = have;
  let low = have;
  let cross: { day: number; what: string } | null = have < 0 ? { day: start, what: "" } : null;
  let i = 0;
  for (let d = start; d <= end; d++) {
    if (d > cut) {
      left -= daily;
      if (!cross && left < 0) cross = { day: d, what: "" };
    }
    for (; i < lines.length && (lines[i] as Line).day <= d; i++) {
      const l = lines[i] as Line;
      left += l.amount;
      if (!cross && left < 0) cross = { day: d, what: l.what };
    }
    if (left < low) low = left;
  }
  return { low, cross };
}

/**
 * From the newest balance to the day before the first money coming in after the try is paid. Null when
 * the try has no price. Everyday spending at the low end of its usual range counts as the days pass, so
 * "short" means the bills, the try and the lightest usual week still do not fit.
 */
export function moneyFor(items: Item[], today: Day, trying: Item): Money | null {
  const payDay = payDayOf(trying, today);
  if (!payDay || typeof trying.amount !== "number") return null;
  const now = num(today);
  const pay = num(payDay);
  const month = monthOf(pay);

  // The newest reading of each account, if it is recent enough to stand for today.
  const newest = new Map<string, { day: number; amount: number }>();
  for (const i of items) {
    const on = spanOf(i);
    if (!i.have || typeof i.amount !== "number" || !on) continue;
    const day = num(on.from);
    if (day > now || now - day > FRESH_DAYS) continue;
    const key = i.basis?.ref ?? i.id;
    const seen = newest.get(key);
    if (!seen || day > seen.day) newest.set(key, { day, amount: i.amount });
  }
  if (!newest.size) return { kind: "unseen", month };
  const readings = [...newest.values()];
  const cut = Math.min(...readings.map((r) => r.day));
  const have = readings.reduce((s, r) => s + r.amount, 0);

  // Money already settled to move after the balance was read. The try is always counted.
  const byId = new Map(items.map((i) => [i.id, i]));
  const lines: Line[] = [{ what: trying.title, day: Math.max(pay, cut), amount: trying.amount }];
  const horizon = Math.max(pay, now) + LOOK_AHEAD;
  for (const i of items) {
    if (!i.yes || i.have || i.id === trying.id || typeof i.amount !== "number") continue;
    if (i.pay && !ruleOf(i)) {
      const d = num(i.pay);
      if (d > cut && d <= horizon) lines.push({ what: i.title, day: d, amount: i.amount });
      continue;
    }
    for (const o of occurrences(i, byId, cut + 1, horizon)) {
      if (o.s > cut) lines.push({ what: i.title, day: o.s, amount: i.amount });
    }
  }
  lines.sort((x, y) => x.day - y.day || x.amount - y.amount);
  const income = lines.find((l) => l.amount > 0 && l.day > pay);
  if (!income) return { kind: "unseen", month };
  const end = income.day - 1;
  const inWindow = lines.filter((l) => l.day <= end);
  const left = Math.round(have + inWindow.reduce((s, l) => s + l.amount, 0));

  const usual = items.filter((i) => i.yes && Array.isArray(i.amount)).map((i) => i.amount as [number, number]);
  const lo = usual.reduce((s, [a, b]) => s + Math.min(Math.abs(a), Math.abs(b)), 0) / 7;
  const hi = usual.reduce((s, [a, b]) => s + Math.max(Math.abs(a), Math.abs(b)), 0) / 7;
  const start = Math.min(cut, pay);

  const light = walk(start, cut, end, have, inWindow, lo);
  if (light.cross) {
    return { kind: "short", short: Math.ceil(-light.low), on: iso(light.cross.day), what: light.cross.what };
  }
  if (!usual.length) return { kind: "no-usual", month, left };
  const days = end - cut;
  const heavy = walk(start, cut, end, have, inWindow, hi);
  if (!heavy.cross) return { kind: "fine", month, left };
  return { kind: "tight", month, left, usual: [Math.round(lo * days), Math.round(hi * days)], until: iso(end) };
}
