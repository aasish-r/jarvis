// Random weeks, checked against the promises the rules make. Every title and figure is invented.
// fast-check 5's `assert` returns a promise: without `await` a failure never reaches the test.
import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  accept,
  everyWeekend,
  HEADLINE_MAX,
  type Item,
  iso,
  layOut,
  moneyFor,
  num,
  type Range,
  roomIn,
  tryYes,
} from "../src/index.ts";

const T = num("2027-01-06");
const day = (k: number) => iso(T + k);
const range: Range = { today: day(0), from: day(-3), to: day(41) };
const TITLES = ["Long run", "Shop hours", "Swims", "Piano lessons", "Run", "Glazing", "Dad’s call", "Team lunch"];

const piece = fc.record({
  kind: fc.constantFrom("whole", "part", "rule", "n", "bill"),
  at: fc.integer({ min: -6, max: 45 }),
  len: fc.integer({ min: 1, max: 4 }),
  hours: fc.constantFrom(0.5, 1, 2, 2.5, 3, 4, 5, 6, 8),
  flex: fc.boolean(),
  days: fc.integer({ min: 1, max: 127 }),
  n: fc.integer({ min: 1, max: 5 }),
  until: fc.option(fc.integer({ min: 0, max: 50 }), { nil: undefined }),
  want: fc.integer({ min: -1, max: 2 }),
  title: fc.constantFrom(...TITLES),
  amount: fc.integer({ min: -30000, max: -100 }),
});
const trial = fc.record({
  kind: fc.constantFrom("whole", "whole", "part", "rule", "project"),
  at: fc.integer({ min: -2, max: 40 }),
  len: fc.integer({ min: 1, max: 9 }),
  hours: fc.constantFrom(1, 3, 4, 6, 9),
  flex: fc.boolean(),
  days: fc.integer({ min: 1, max: 127 }),
  want: fc.integer({ min: 0, max: 2 }),
  amount: fc.option(fc.integer({ min: -60000, max: -500 }), { nil: undefined }),
});
const world = fc.record({
  wants: fc.array(fc.option(fc.integer({ min: 0, max: 60 }), { nil: null }), { minLength: 1, maxLength: 3 }),
  pieces: fc.array(piece, { maxLength: 18 }),
  balance: fc.option(fc.integer({ min: 0, max: 200000 }), { nil: undefined }),
  trial,
});

const mask = (bits: number) => [...Array(7)].map((_, i) => ((bits >> i) & 1 ? "x" : "-")).join("");

type World = typeof world extends fc.Arbitrary<infer W> ? W : never;

function build(w: World): { items: Item[]; trying: Item } {
  const items: Item[] = w.wants.map((at, i) => ({
    id: `w${i}`,
    of: null,
    title: `Want ${i}`,
    yes: true,
    when: at == null ? null : { from: day(at) },
  }));
  w.pieces.forEach((p, i) => {
    const base = {
      id: `p${i}`,
      of: p.want >= 0 && p.want < w.wants.length ? `w${p.want}` : null,
      title: p.title,
      yes: true,
    };
    if (p.kind === "whole") items.push({ ...base, when: { from: day(p.at), to: day(p.at + p.len - 1) } });
    if (p.kind === "part") items.push({ ...base, hours: p.hours, flex: p.flex, when: { from: day(p.at) } });
    if (p.kind === "rule") {
      const rule = { days: mask(p.days), from: day(p.at), ...(p.until != null ? { until: day(p.at + p.until) } : {}) };
      items.push({ ...base, hours: p.hours, flex: p.flex, when: { rule } });
    }
    if (p.kind === "n") items.push({ ...base, hours: 1, when: { rule: { n: p.n, from: day(p.at) } } });
    if (p.kind === "bill") items.push({ ...base, hours: 0, amount: p.amount, when: { from: day(p.at) } });
  });
  if (w.balance != null) {
    items.push({
      id: "bal",
      of: null,
      title: "In the bank",
      have: true,
      amount: w.balance,
      yes: true,
      when: { from: day(-1) },
    });
    items.push({
      id: "sal",
      of: null,
      title: "Salary",
      hours: 0,
      amount: 90000,
      yes: true,
      when: { rule: { at: 1, from: day(-40) } },
    });
    items.push({ id: "usual", of: null, title: "Everyday", hours: 0, amount: [1400, 4900], yes: true, when: null });
  }
  const t = w.trial;
  const price = t.amount != null ? { amount: t.amount } : {};
  const span = { from: day(t.at), to: day(t.at + t.len - 1) };
  const want = items.find((i) => i.id === `w${t.want % w.wants.length}`) as Item;
  const trying: Item =
    t.kind === "project"
      ? { ...want, when: { from: day(t.at) } }
      : t.kind === "whole"
        ? { id: "try", of: null, title: "Trip", yes: false, when: span, ...price }
        : t.kind === "part"
          ? {
              id: "try",
              of: null,
              title: "Workshop",
              yes: false,
              hours: t.hours,
              flex: t.flex,
              when: { from: day(t.at) },
              ...price,
            }
          : {
              id: "try",
              of: null,
              title: "Classes",
              yes: false,
              hours: t.hours,
              flex: t.flex,
              when: { rule: { days: mask(t.days), from: day(t.at) } },
            };
  return { items, trying };
}

const freeze = <X>(x: X): X => {
  if (x && typeof x === "object" && !Object.isFrozen(x)) {
    Object.freeze(x);
    for (const v of Object.values(x)) freeze(v);
  }
  return x;
};
// By item, not key: a dated item that moved is kept under its new day, so its key changes with it.
const placed = (ps: { item: Item; from: string; to: string; state: string }[]) =>
  ps
    .filter((p) => p.state !== "lost")
    .map((p) => `${p.item.id} ${p.from} ${p.to}`)
    .sort();

describe("promises, on random weeks", () => {
  it("trying writes nothing", async () => {
    await fc.assert(
      fc.property(world, (w) => {
        const { items, trying } = build(w);
        const copy = structuredClone({ items, trying });
        freeze(items);
        freeze(trying);
        tryYes(items, trying, range);
        everyWeekend(items, trying, range);
        roomIn(items, range, trying);
        moneyFor(items, range.today, trying);
        expect({ items, trying }).toEqual(copy);
      }),
    );
  });
  it("keeping a try, the weeks then agree with what the try showed", async () => {
    await fc.assert(
      fc.property(world, (w) => {
        const { items, trying } = build(w);
        const v = tryYes(items, trying, range);
        expect(placed(layOut(accept(items, v), range).pieces)).toEqual(placed(v.weeks.pieces));
      }),
      { numRuns: 300 },
    );
  });
  it("undo is exact: the old list is untouched and lays out as before", async () => {
    await fc.assert(
      fc.property(world, (w) => {
        const { items, trying } = build(w);
        const before = layOut(items, range);
        const copy = structuredClone(items);
        accept(items, tryYes(items, trying, range));
        expect(items).toEqual(copy);
        expect(layOut(items, range)).toEqual(before);
      }),
    );
  });
  it("no piece is moved into the past", async () => {
    await fc.assert(
      fc.property(world, (w) => {
        const { items, trying } = build(w);
        const moved = [
          ...tryYes(items, trying, range).weeks.pieces.filter((p) => p.state === "moved"),
          ...everyWeekend(items, trying, range).flatMap((x) => x.moved),
        ];
        for (const p of moved) expect(p.from >= range.today).toBe(true);
      }),
    );
  });
  it("a blank day is never called free, and every headline is short", async () => {
    await fc.assert(
      fc.property(world, (w) => {
        const { items, trying } = build(w);
        const all = [tryYes(items, trying, range), ...everyWeekend(items, trying, range)];
        for (const v of all) {
          expect(v.headline).not.toMatch(/free/i);
          expect(v.headline.length).toBeLessThanOrEqual(HEADLINE_MAX);
          const quiet =
            !v.moved.length &&
            !v.lost.length &&
            !v.squeezed?.length &&
            !v.givesUp?.length &&
            !v.gains?.length &&
            v.money?.kind !== "short" &&
            !v.headline.startsWith("That’s");
          if (quiet) expect(v.headline).toBe("It fits. Nothing I know of has to move.");
        }
      }),
    );
  });
  it("each weekend says what trying it on its own says", async () => {
    await fc.assert(
      fc.property(world, (w) => {
        const { items, trying } = build(w);
        for (const x of everyWeekend(items, trying, range)) {
          const v = tryYes(items, x.trying, range);
          const { weeks, ...rest } = v;
          expect({ ...x, from: undefined, to: undefined }).toEqual({
            ...rest,
            clash: weeks.clash,
            from: undefined,
            to: undefined,
          });
        }
      }),
      { numRuns: 60 },
    );
  });
});
