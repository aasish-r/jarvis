import { describe, expect, it } from "vitest";
import { type Item, moneyFor, payDayOf, tryYes } from "../src/index.ts";
import { goa, meera, range, withBalance } from "./meera.ts";

const today = range.today;

describe("when the money moves", () => {
  it("pays a trip-like booking today, a part-day plan on its day, and a stated pay day on that day", () => {
    expect(payDayOf(goa("2027-01-15", "2027-01-17"), today)).toBe(today);
    const dinner: Item = {
      id: "d",
      of: null,
      title: "Dinner",
      hours: 3,
      amount: -3000,
      when: { from: "2027-01-20" },
      yes: false,
    };
    expect(payDayOf(dinner, today)).toBe("2027-01-20");
    expect(payDayOf(goa("2027-01-15", "2027-01-17", { pay: "2027-01-02" }), today)).toBe("2027-01-02");
    expect(payDayOf({ ...dinner, when: null }, today)).toBe(today);
    expect(payDayOf({ ...dinner, amount: 5000 }, today)).toBeNull();
  });
  it("so the same trip costs the same on any weekend", () => {
    const a = tryYes(meera, goa("2027-01-15", "2027-01-17"), range).money;
    const b = tryYes(meera, goa("2027-01-29", "2027-01-31"), range).money;
    expect(a).toEqual(b);
  });
});

describe("what the money says", () => {
  it("is too soon when a bill will not clear, counting the lightest usual spending as the days pass", () => {
    // 64,200 − 28,000 Goa − 15,000 − 6,000 − 18,400 = −3,200 on 28 Dec, and 11 days at 300 make it −6,500.
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17"), range);
    expect(v.money).toEqual({ kind: "short", short: 7100, on: "2026-12-28", what: "The card bill" });
    expect(v.headline).toBe("Too soon. The card bill won’t clear.");
  });
  it("is too soon when the bills clear but everyday spending runs out before payday", () => {
    // 71,000 leaves 3,600 after the bills; 13 days at 300 is 3,900.
    const v = tryYes(withBalance(71000), goa("2027-01-15", "2027-01-17"), range);
    expect(v.money).toEqual({ kind: "short", short: 300, on: "2026-12-30", what: "" });
    expect(v.headline).toBe("Too soon. Money runs short before payday.");
  });
  // A mid-January trip starts after the 31 Dec salary, and the salary is known past it, so the money is looked at
  // up to the trip and its own payday: through 30 Jan, with the salary, the rent and the money set aside.
  it("is tight when the low end of usual spending fits and the high end does not", () => {
    // 75,000 − 28,000 Goa − 15,000 − 6,000 − 18,400 + 92,000 − 22,000 − 40,000 = 37,600; 44 days of usual spending.
    expect(moneyFor(withBalance(75000), today, goa("2027-01-15", "2027-01-17"))).toEqual({
      kind: "tight",
      month: "January",
      left: 37600,
      usual: [13200, 42743],
      until: "2027-01-30",
    });
  });
  it("is fine when even the high end fits", () => {
    expect(moneyFor(withBalance(120000), today, goa("2027-01-15", "2027-01-17"))).toEqual({
      kind: "fine",
      month: "January",
      left: 82600,
      until: "2027-01-30",
    });
  });
  it("says what is left when it knows no usual spending", () => {
    const items = withBalance(120000).filter((i) => i.id !== "every");
    expect(moneyFor(items, today, goa("2027-01-15", "2027-01-17"))).toEqual({
      kind: "no-usual",
      month: "January",
      left: 82600,
      until: "2027-01-30",
    });
  });
  it("looks at the month of a stated pay day, through to the next salary", () => {
    expect(moneyFor(meera, today, goa("2027-01-15", "2027-01-17", { pay: "2027-01-10" }))).toEqual({
      kind: "tight",
      month: "January",
      left: 26800,
      usual: [13200, 42743],
      until: "2027-01-30",
    });
  });
  it("for a trip after payday, says which month it speaks for: the trip's when the pay is known that far", () => {
    // Paid today, the trip is in February: the money is followed through to the day before February's salary.
    const far = moneyFor(withBalance(120000), today, goa("2027-02-05", "2027-02-07"));
    expect(far).toMatchObject({ month: "February", until: "2027-02-27" });
    // With one known salary and nothing after it, it can only speak for this month, and says so.
    const once = withBalance(120000).map((i) =>
      i.id === "sal" ? { ...i, when: { from: "2026-12-31" }, hours: 0 } : i,
    );
    expect(moneyFor(once, today, goa("2027-02-05", "2027-02-07"))).toMatchObject({
      month: "December",
      until: "2026-12-30",
    });
  });
  it("sees a bill in the trip's own month that this month's money hides", () => {
    // Fine through December and January; a 1 Feb bill of 2,00,000 does not clear before the February salary.
    const items: Item[] = [
      ...withBalance(120000),
      { id: "fee", of: null, title: "School fee", hours: 0, amount: -200000, yes: true, when: { from: "2027-02-01" } },
    ];
    const v = tryYes(items, goa("2027-02-05", "2027-02-07"), range);
    expect(v.money).toMatchObject({ kind: "short", what: "School fee" });
    expect(v.headline).toBe("Too soon. School fee won’t clear.");
  });
  it("shows no money for a yes without a price", () => {
    expect(tryYes(meera, goa("2027-01-15", "2027-01-17", { amount: undefined }), range).money).toBeNull();
  });
  it("admits it can't see the month without a recent balance or money coming in", () => {
    const noBalance = meera.filter((i) => i.id !== "bal");
    expect(moneyFor(noBalance, today, goa("2027-01-15", "2027-01-17"))).toEqual({ kind: "unseen", month: "December" });
    const stale = meera.map((i) => (i.id === "bal" ? { ...i, when: { from: "2026-12-01" } } : i));
    expect(moneyFor(stale, today, goa("2027-01-15", "2027-01-17"))).toEqual({ kind: "unseen", month: "December" });
    const noSalary = meera.filter((i) => i.id !== "sal");
    expect(moneyFor(noSalary, today, goa("2027-01-15", "2027-01-17"))).toEqual({ kind: "unseen", month: "December" });
  });
});

describe("the balance", () => {
  const concert: Item = {
    id: "c",
    of: null,
    title: "Concert",
    hours: 3,
    amount: -25000,
    when: { from: "2026-12-18" },
    yes: false,
  };
  const base: Item[] = [
    { id: "b", of: null, title: "In the bank", have: true, amount: 30000, yes: true, when: { from: "2026-12-14" } },
    { id: "p", of: null, title: "Phone bill", hours: 0, amount: -10000, yes: true, when: { from: "2026-12-16" } },
    { id: "s", of: null, title: "Salary", hours: 0, amount: 50000, yes: true, when: { from: "2026-12-20" } },
  ];
  it("counts a bill that fell between the reading and today", () => {
    expect(moneyFor(base, today, concert)).toEqual({ kind: "short", short: 5000, on: "2026-12-18", what: "Concert" });
  });
  it("uses only the newest reading of an account", () => {
    const two: Item[] = [
      ...base.slice(1),
      {
        id: "old",
        of: null,
        title: "Bank",
        have: true,
        amount: 90000,
        yes: true,
        when: { from: "2026-12-13" },
        basis: { kind: "mail", note: "bank alert", on: "2026-12-13", ref: "acct-1" },
      },
      {
        id: "new",
        of: null,
        title: "Bank",
        have: true,
        amount: 40000,
        yes: true,
        when: { from: "2026-12-16" },
        basis: { kind: "mail", note: "bank alert", on: "2026-12-16", ref: "acct-1" },
      },
    ];
    // 40,000 read on 16 Dec; the phone bill that day is already in it. 40,000 − 25,000 = 15,000 left.
    expect(moneyFor(two, today, concert)).toEqual({
      kind: "no-usual",
      month: "December",
      left: 15000,
      until: "2026-12-19",
    });
  });
});

describe("a price with no day", () => {
  // "Saving for a scooter, 95k": wanted, priced, not placed. Trying it is a question about money alone.
  const scooter = (amount: number): Item => ({
    id: "scooter",
    of: null,
    title: "Scooter",
    when: null,
    amount,
    yes: false,
  });

  it("can be tried, is paid today, and moves nothing", () => {
    expect(payDayOf(scooter(-95000), today)).toBe(today);
    const v = tryYes(withBalance(250000), scooter(-95000), range);
    expect(v.moved).toEqual([]);
    expect(v.lost).toEqual([]);
    expect(v.money).toEqual(moneyFor(withBalance(250000), today, scooter(-95000)));
  });

  it("says what the money says in plain words, never what the days say", () => {
    const line = (items: Item[], amount: number) => tryYes(items, scooter(amount), range).headline;
    expect(line(withBalance(250000), -95000)).toBe("Paid today, it fits, even with your usual spending.");
    expect(line(withBalance(75000), -28000)).toBe("Paid today, it fits only if spending stays light.");
    expect(line(meera, -95000)).toMatch(/^Too soon\. .+ won’t clear\.$/);
    expect(
      line(
        meera.filter((i) => !i.have),
        -95000,
      ),
    ).toBe("Paid today: I can’t see December’s money yet.");
    const lines = [250000, 75000, 1000].map((b) => line(withBalance(b), -95000));
    for (const l of lines) {
      expect(l.length).toBeLessThanOrEqual(60);
      expect(l).not.toMatch(/\d|free|nothing i know of has to move/i);
    }
  });

  it("a stated pay day is the day it is paid", () => {
    const v = tryYes(withBalance(250000), { ...scooter(-95000), pay: "2027-01-05" }, range);
    expect(v.headline).toMatch(/^Paid 5 Jan/);
  });
});
