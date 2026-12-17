// Grades a reading against the expected items of one eval sentence. "wrong" means the reader said something
// untrue; "declined" means it said nothing. Only wrong is a failure of the careful reader.
import type { Item } from "days";
import type { Reading } from "../src/types.ts";

export interface Expected {
  title: string;
  when: Item["when"];
  hours?: number | null;
  yes?: boolean;
  amount?: number | [number, number];
  have?: boolean;
  ask?: "when";
  flex?: boolean;
  /** A want id from the eval's items, `new:N` for the Nth expected item, or null. */
  of?: string | null;
}

export interface Graded {
  outcome: "right" | "declined" | "wrong";
  why: string[];
}

const norm = (w: Item["when"]): unknown => {
  if (!w) return null;
  if ("from" in w) return { from: w.from, to: w.to ?? w.from };
  const { days, n, at, from, until } = w.rule;
  return { days: days ?? null, n: n ?? null, at: at ?? null, from, until: until ?? null };
};
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function check(e: Expected, p: Reading["proposed"][number]): string[] {
  const it = p.item;
  const why: string[] = [];
  const title = it.title.toLowerCase().replace(/’/g, "'");
  if (e.title && !title.includes(e.title.toLowerCase())) why.push(`title "${it.title}" lacks "${e.title}"`);
  if (!same(norm(it.when), norm(e.when))) why.push(`when ${JSON.stringify(it.when)}`);
  if ("hours" in e && (it.hours ?? null) !== e.hours) why.push(`hours ${it.hours}`);
  if ("yes" in e && it.yes !== e.yes) why.push(`yes ${it.yes}`);
  if (!same(it.amount ?? null, e.amount ?? null)) why.push(`amount ${JSON.stringify(it.amount)}`);
  if (Boolean(it.have) !== Boolean(e.have)) why.push(`have ${it.have}`);
  if ((p.ask ?? null) !== (e.ask ?? null)) why.push(`ask ${p.ask}`);
  if ("flex" in e && Boolean(it.flex) !== e.flex) why.push(`flex ${it.flex}`);
  return why;
}

function permutations<T>(xs: T[]): T[][] {
  if (xs.length <= 1) return [xs];
  return xs.flatMap((x, i) => permutations([...xs.slice(0, i), ...xs.slice(i + 1)]).map((r) => [x, ...r]));
}

export function grade(expect: Expected[], reading: Reading | null): Graded {
  if (!reading) return { outcome: "declined", why: [] };
  const got = reading.proposed;
  if (got.length !== expect.length)
    return { outcome: "wrong", why: [`${got.length} items, expected ${expect.length}`] };
  let best: string[] | null = null;
  for (const order of permutations(got)) {
    const why = expect.flatMap((e, i) => {
      const p = order[i];
      if (!p) return ["missing"];
      const w = check(e, p);
      if ("of" in e) {
        const want = e.of?.startsWith("new:") ? (order[Number(e.of.slice(4))]?.item.id ?? "?") : (e.of ?? null);
        if ((p.item.of ?? null) !== want) w.push(`of ${p.item.of}`);
      }
      return w.map((x) => `item ${i}: ${x}`);
    });
    if (!why.length) return { outcome: "right", why: [] };
    if (!best || why.length < best.length) best = why;
  }
  return { outcome: "wrong", why: best ?? [] };
}
