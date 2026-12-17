// What a money verdict is made of. The parts a screen shows must add up to the figure the verdict states, to the
// rupee, on any weeks. Every title and figure is invented.
// fast-check 5's `assert` returns a promise: without `await` a failure never reaches the test.
import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { type Item, iso, moneyFor, moneySum, num, tryYes } from "../src/index.ts";
import { goa, meera, range, withBalance } from "./meera.ts";

const T = num("2026-12-17");
const day = (k: number) => iso(T + k);

const money = fc.record({
  accounts: fc.array(
    fc.record({ amount: fc.double({ min: -5000, max: 300000, noNaN: true }), age: fc.integer({ min: -2, max: 9 }) }),
    { maxLength: 3 },
  ),
  pay: fc.array(
    fc.record({
      amount: fc.double({ min: 1000, max: 150000, noNaN: true }),
      at: fc.integer({ min: 1, max: 31 }),
      once: fc.boolean(),
      on: fc.integer({ min: -3, max: 80 }),
    }),
    { maxLength: 2 },
  ),
  bills: fc.array(
    fc.record({
      amount: fc.double({ min: -90000, max: -10, noNaN: true }),
      on: fc.integer({ min: -10, max: 90 }),
      monthly: fc.boolean(),
      paid: fc.option(fc.integer({ min: -5, max: 40 }), { nil: undefined }),
    }),
    { maxLength: 8 },
  ),
  usual: fc.option(fc.tuple(fc.integer({ min: 0, max: 9000 }), fc.integer({ min: 0, max: 20000 })), {
    nil: undefined,
  }),
  trial: fc.record({
    kind: fc.constantFrom("trip", "part", "none", "bill"),
    at: fc.integer({ min: 0, max: 100 }),
    len: fc.integer({ min: 1, max: 5 }),
    amount: fc.double({ min: -200000, max: -1, noNaN: true }),
    pay: fc.option(fc.integer({ min: 0, max: 60 }), { nil: undefined }),
  }),
});
type World = typeof money extends fc.Arbitrary<infer W> ? W : never;

function build(w: World): { items: Item[]; trying: Item } {
  const items: Item[] = [];
  w.accounts.forEach((a, i) => {
    items.push({
      id: `a${i}`,
      of: null,
      title: `Account ${i}`,
      have: true,
      yes: true,
      amount: a.amount,
      when: { from: day(-a.age) },
      basis: { kind: "mail", note: "Invented bank", on: day(-a.age), ref: `acct-${i}` },
    });
  });
  w.pay.forEach((p, i) => {
    items.push({
      id: `in${i}`,
      of: null,
      title: `Pay ${i}`,
      hours: 0,
      yes: true,
      amount: p.amount,
      when: p.once ? { from: day(p.on) } : { rule: { at: p.at, from: day(-40) } },
    });
  });
  w.bills.forEach((b, i) => {
    items.push({
      id: `b${i}`,
      of: null,
      title: `Bill ${i}`,
      hours: 0,
      yes: true,
      amount: b.amount,
      when: b.monthly ? { rule: { at: ((b.on % 28) + 28) % 28 || 1, from: day(-20) } } : { from: day(b.on) },
      ...(b.paid != null && !b.monthly ? { pay: day(b.paid) } : {}),
    });
  });
  if (w.usual) items.push({ id: "u", of: null, title: "Everyday", hours: 0, yes: true, amount: w.usual, when: null });
  const t = w.trial;
  const base = { id: "try", of: null, title: "The try", yes: false, amount: t.amount };
  const trying: Item =
    t.kind === "trip"
      ? { ...base, when: { from: day(t.at), to: day(t.at + t.len - 1) } }
      : t.kind === "part"
        ? { ...base, hours: 3, when: { from: day(t.at) } }
        : t.kind === "bill"
          ? { ...base, hours: 0, when: { from: day(t.at) } }
          : { ...base, when: null };
  return { items, trying: t.pay != null ? { ...trying, pay: day(t.pay) } : trying };
}

const total = (parts: { effect: number }[]) => parts.reduce((s, p) => s + p.effect, 0);

describe("what a money verdict is made of", () => {
  it("adds up to the verdict's own figure exactly, on any weeks", async () => {
    await fc.assert(
      fc.property(money, (w) => {
        const { items, trying } = build(w);
        const m = moneyFor(items, day(0), trying);
        const s = moneySum(items, day(0), trying);
        if (!m || m.kind === "unseen") {
          expect(s).toBeNull();
          return;
        }
        expect(s).not.toBeNull();
        if (!s) return;
        expect(s.money).toEqual(m);
        expect(s.figure).toBe(m.kind === "short" ? -m.short : m.left);
        expect(total(s.parts)).toBe(s.figure);
        // Every part is a real item, the try, or usual spending; each balance at most once.
        const ids = new Set([...items.map((i) => i.id), trying.id, "usual"]);
        for (const p of s.parts) {
          expect(ids.has(p.id)).toBe(true);
          expect(Number.isInteger(p.effect)).toBe(true);
        }
        const balances = s.parts.filter((p) => p.kind === "balance").map((p) => p.id);
        expect(new Set(balances).size).toBe(balances.length);
        // Short is short somewhere; anything else counts the try, once.
        if (m.kind === "short") expect(s.figure).toBeLessThan(0);
        else expect(s.parts.filter((p) => p.kind === "try")).toHaveLength(1);
      }),
      { numRuns: 400 },
    );
  });

  it("lists Meera's balance, salary, bills and the trip, for a trip after payday", () => {
    const s = moneySum(withBalance(120000), range.today, goa("2027-01-15", "2027-01-17"));
    expect(s?.figure).toBe(82600);
    expect(s?.parts.map((p) => [p.title, p.effect])).toEqual([
      ["In the bank", 120000],
      ["Goa", -28000],
      ["Kiln deposit", -15000],
      ["Gift", -6000],
      ["The card bill", -18400],
      ["Salary", 92000],
      ["Rent", -22000],
      ["Set aside", -40000],
    ]);
  });

  it("names usual spending up to the lowest day when money runs short", () => {
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17"), range);
    const s = moneySum(meera, range.today, goa("2027-01-15", "2027-01-17"));
    expect(v.money?.kind).toBe("short");
    const usual = s?.parts.find((p) => p.kind === "usual");
    expect(usual?.effect).toBeLessThan(0);
    expect(total(s?.parts ?? [])).toBe(s?.figure);
  });

  it("has nothing to add up when the money can't be seen", () => {
    expect(
      moneySum(
        meera.filter((i) => !i.have),
        range.today,
        goa("2027-01-15", "2027-01-17"),
      ),
    ).toBeNull();
    expect(moneySum(meera, range.today, goa("2027-01-15", "2027-01-17", { amount: undefined }))).toBeNull();
  });
});
