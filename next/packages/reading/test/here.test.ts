import type { Item } from "days";
import { describe, expect, it } from "vitest";
import { type Expected, grade } from "../eval/grade.ts";
import heldout from "../eval/heldout.json" with { type: "json" };
import messy from "../eval/messy.json" with { type: "json" };
import sentences from "../eval/sentences.json" with { type: "json" };
import { type ReadContext, readHere } from "../src/index.ts";

// Thursday. Meera and her plans are invented.
const today = "2026-12-17";
const race: Item = { id: "race", of: null, title: "Half marathon", when: { from: "2027-02-21" }, yes: true };
const ctx = (items: Item[] = []): ReadContext => {
  let n = 0;
  return { today, items, id: () => `n${n++}` };
};
const one = (text: string, items: Item[] = []) => readHere(text, ctx(items))?.proposed ?? null;

describe("reading on the device", () => {
  it("reads a trip with a person, a range and a price", () => {
    expect(one("goa with ravi 15-17 jan, 28k")).toEqual([
      {
        item: {
          id: "n0",
          of: null,
          title: "Goa with ravi",
          when: { from: "2027-01-15", to: "2027-01-17" },
          hours: null,
          yes: true,
          amount: -28000,
          basis: { kind: "said", note: "your sentence", on: today },
        },
      },
    ]);
  });

  it("links a rhythm to the want it serves, in the same sentence or already kept", () => {
    const same = one("half marathon on 21 feb, long runs on saturdays");
    expect(same?.[1]?.item).toMatchObject({ of: "n0", hours: 2.5, flex: true, when: { rule: { days: "-----S-" } } });
    expect(one("long runs on saturdays till the race", [race])?.[0]?.item.of).toBe("race");
  });

  it("declines a link it cannot find, rather than guess", () => {
    expect(one("long runs on saturdays till the race")).toBeNull();
  });

  it("keeps a one-day trip to one day, and a weekend to Saturday and Sunday", () => {
    expect(one("goa on 16 jan")?.[0]?.item.when).toEqual({ from: "2027-01-16" });
    expect(one("trip this weekend")?.[0]?.item.when).toEqual({ from: "2026-12-19", to: "2026-12-20" });
    expect(one("trip next weekend")?.[0]?.item.when).toEqual({ from: "2026-12-26", to: "2026-12-27" });
    // On a Sunday, this weekend is what is left of it.
    expect(readHere("trip this weekend", { today: "2026-12-20", items: [] })?.proposed[0]?.item.when).toEqual({
      from: "2026-12-20",
    });
  });

  it("reads dates day first, across months and years", () => {
    expect(one("dinner on 12/01")?.[0]?.item.when).toEqual({ from: "2027-01-12" });
    expect(one("kerala 28 dec - 3 jan")?.[0]?.item.when).toEqual({ from: "2026-12-28", to: "2027-01-03" });
  });

  it("asks when for vague times, and never invents a day", () => {
    for (const text of ["goa in mid-january", "goa sometime", "goa soon", "a weekend in goa", "goa next month"]) {
      const p = one(text)?.[0];
      expect(p?.item.when, text).toBeNull();
      expect(p?.ask, text).toBe("when");
    }
  });

  it("tells weighing from deciding", () => {
    expect(one("maybe a new laptop, 90k")?.[0]?.item.yes).toBe(false);
    expect(one("should I buy a bike for 1.5 lakh?")?.[0]?.item.yes).toBe(false);
    expect(one("what if goa on 16 jan")?.[0]?.item.yes).toBe(false);
    expect(one("goa on 16 jan")?.[0]?.item.yes).toBe(true);
  });

  it("reads money: balances, bills, salary and everyday spending", () => {
    expect(one("I have 64,200 in the bank")?.[0]?.item).toMatchObject({
      have: true,
      amount: 64200,
      when: { from: today },
    });
    expect(one("rent 22000 on the 1st")?.[0]?.item).toMatchObject({
      amount: -22000,
      hours: 0,
      when: { rule: { at: 1 } },
    });
    expect(one("salary 92k on last day of month")?.[0]?.item).toMatchObject({
      amount: 92000,
      when: { rule: { at: 31 } },
    });
    expect(one("I spend 3-5k a week")?.[0]?.item).toMatchObject({ amount: [3000, 5000], when: null });
    expect(one("hotel $400 on 3 jan")?.[0]?.currency).toBe("USD");
  });

  it("declines rather than say something untrue", () => {
    for (const text of [
      "10k run on sunday", // a distance, not money
      "dinner friday or saturday",
      "yoga every other saturday",
      "dinner on 31/02",
      "party on 8 dec", // just gone: probably the past
      "paid rent 22000 on the 1st",
      "no gym this week",
      "meeting moved to friday",
      "rent goes up to 24k from feb",
      "pick up kids at 4pm every weekday", // no idea how long
      "call ravi on +44 7700 900123",
      "I have 2 kids",
    ]) {
      expect(one(text), text).toBeNull();
    }
  });

  it("never lets an activity take every day for more than two weeks, but lets a trip", () => {
    // Seven weeks of whole days would swallow everything else in them: ask instead.
    for (const text of [
      "training from 4 jan till 21 feb",
      "training from 4 jan for 7 weeks",
      "classes 4 jan till 21 feb",
      "course from 4 jan to 21 feb",
      "exams 4 jan to 21 jan",
      "night shifts 4 jan to 25 jan",
    ])
      expect(one(text), text).toBeNull();
    expect(one("training 4 jan to 17 jan")?.[0]?.item.when).toEqual({ from: "2027-01-04", to: "2027-01-17" });
    expect(one("trip to europe from 4 jan till 21 feb")?.[0]?.item.when).toEqual({
      from: "2027-01-04",
      to: "2027-02-21",
    });
    expect(one("vacation 4 jan to 25 jan")?.[0]?.item.hours).toBeNull();
  });

  it("puts no figure on money said without one, or on a yearly salary", () => {
    for (const text of [
      "few lakhs for a car",
      "new car, couple of lakhs",
      "laptop few thousand rupees",
      "I make 18 LPA",
    ])
      expect(one(text), text).toBeNull();
  });
});

describe("the eval sentences, on the device", () => {
  const run = (set: typeof sentences) => {
    const tally = { right: 0, declined: 0, wrong: 0 };
    const wrong: string[] = [];
    for (const s of set.sentences) {
      let n = 0;
      const reading = readHere(s.text, { today: set.today, items: set.items as Item[], id: () => `id${n++}` });
      const g = grade(s.expect as Expected[], reading);
      tally[g.outcome]++;
      if (g.outcome === "wrong") wrong.push(`${s.text}: ${g.why.join("; ")}`);
    }
    return { tally, wrong };
  };

  it("gets none of the 40 wrong", () => {
    const { tally, wrong } = run(sentences);
    expect(wrong).toEqual([]);
    expect(tally.right).toBeGreaterThanOrEqual(38);
  });

  it("gets none of the held-out 20 wrong", () => {
    const { wrong } = run(heldout as typeof sentences);
    expect(wrong).toEqual([]);
  });

  it("gets none of the messy typing wrong, and reads most of it", () => {
    const { tally, wrong } = run(messy as typeof sentences);
    expect(wrong).toEqual([]);
    expect(tally.right).toBeGreaterThanOrEqual(40);
  });
});
