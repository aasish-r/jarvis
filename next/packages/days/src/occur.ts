// Where an item falls on the calendar, before anything is moved. Shared by the weeks and the money.
import { dayOfMonth, iso, lastOfMonth, num, weekday } from "./dates.ts";
import type { Item, Rule, Span } from "./types.ts";

/** One stretch of days an item takes, as day numbers. Mutable while the weeks are being worked out. */
export interface Occ {
  item: Item;
  /** The want it belongs to. */
  want: string;
  s: number;
  e: number;
  was: number;
  state: "stays" | "moved" | "lost";
  by?: Item;
  /** Part of the yes being tried: it never gives way to a full day. */
  tried?: boolean;
}

export const wantOf = (i: Item): string => i.of ?? i.id;
export const ruleOf = (i: Item): Rule | null => (i.when && "rule" in i.when ? i.when.rule : null);
export const spanOf = (i: Item): Span | null => (i.when && "from" in i.when ? i.when : null);
/** Absent or null hours: the whole day. */
export const wholeDay = (i: Item): boolean => i.hours == null;
/** Takes some hours, not the whole day and not none. */
export const partDay = (i: Item): boolean => i.hours != null && i.hours > 0;

/** The date of a want, as a day number. Infinity when it has none, so it sorts last. */
export function wantDate(want: string, byId: Map<string, Item>): number {
  const w = byId.get(want);
  const span = w && spanOf(w);
  return span ? num(span.from) : Number.POSITIVE_INFINITY;
}

/** The last day a rhythm runs: its own `until`, else the day before its want's date. */
export function lastDay(item: Item, rule: Rule, byId: Map<string, Item>): number {
  if (rule.until) return num(rule.until);
  return item.of ? wantDate(item.of, byId) - 1 : Number.POSITIVE_INFINITY;
}

/** Every stretch an item takes between day numbers `a` and `b`. A times-a-week rhythm has none. */
export function occurrences(item: Item, byId: Map<string, Item>, a: number, b: number): Occ[] {
  const want = wantOf(item);
  const span = spanOf(item);
  if (span) {
    const s = num(span.from);
    const e = Math.max(s, num(span.to ?? span.from));
    return e < a || s > b ? [] : [{ item, want, s, e, was: s, state: "stays" }];
  }
  const rule = ruleOf(item);
  if (!rule || rule.n) return [];
  const out: Occ[] = [];
  const end = Math.min(b, lastDay(item, rule, byId));
  const skip = rule.skip?.length ? new Set(rule.skip) : null;
  for (let d = Math.max(a, num(rule.from)); d <= end; d++) {
    const on = rule.days
      ? (rule.days[weekday(d)] ?? "-") !== "-"
      : rule.at != null && dayOfMonth(d) === Math.min(rule.at, lastOfMonth(d));
    if (!on) continue;
    const day = iso(d);
    if (skip?.has(day)) continue;
    const to = rule.moved?.[day];
    const at = to ? num(to) : d;
    out.push({ item, want, s: at, e: at, was: d, state: "stays" });
  }
  return out;
}
