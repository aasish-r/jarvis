// The app's own small rules where a mistake would mislead: the line that greets a returning person, a title
// cleaned after a day is placed by hand, and an edit that a later read of the same mail must not undo.
// Every person and amount here is invented.
import type { Item } from "days";
import { describe, expect, it } from "vitest";
import { edited, isPurchase, rangeFor } from "../weeks/cost.ts";
import { isMoney, withoutDate, worthKnowing } from "./logic.ts";

const today = "2026-12-17";
const range = rangeFor(today);
const item = (id: string, rest: Partial<Item> = {}): Item => ({
  id,
  of: null,
  title: id,
  when: null,
  yes: true,
  ...rest,
});

describe("the one thing worth knowing about the next two weeks", () => {
  it("says nothing at all when nothing needs saying", () => {
    expect(worthKnowing([item("Goa", { when: { from: "2027-01-15", to: "2027-01-17" } })], range)).toBeNull();
    expect(worthKnowing([], range)).toBeNull();
  });

  it("names two wants that land on the same day, with the day", () => {
    const items = [
      item("w", { title: "Meera’s wedding", when: { from: "2026-12-26" } }),
      item("t", { title: "Wayanad trip", when: { from: "2026-12-26", to: "2026-12-27" } }),
    ];
    expect(worthKnowing(items, range)).toMatch(
      /^(Meera’s wedding and Wayanad trip|Wayanad trip and Meera’s wedding) meet on Sat 26 Dec\.$/,
    );
  });

  it("names a plan that lost its place", () => {
    const items = [
      item("race", { title: "Half marathon", when: { from: "2027-02-21" } }),
      item("runs", { of: "race", title: "Long run", hours: 2, when: { rule: { days: "-----S-", from: today } } }),
      item("trip", { title: "Wayanad trip", when: { from: "2026-12-26", to: "2026-12-27" } }),
    ];
    expect(worthKnowing(items, range)).toBe("Long run on Sat 26 Dec has no place now.");
  });

  it("names the bill that won’t clear before the next pay", () => {
    const items = [
      item("bank", { title: "In the bank", when: { from: today }, hours: 0, have: true, amount: 9000 }),
      item("pay", { title: "Pay", when: { rule: { at: 31, from: today } }, hours: 0, amount: 60000 }),
      item("rent", { title: "Rent", when: { from: "2026-12-28" }, hours: 0, amount: -15000 }),
    ];
    expect(worthKnowing(items, range)).toBe("Rent won’t clear on 28 Dec.");
  });

  it("never calls a day free, and carries no score", () => {
    const items = [
      item("bank", { title: "In the bank", when: { from: today }, hours: 0, have: true, amount: 9000 }),
      item("pay", { title: "Pay", when: { rule: { at: 31, from: today } }, hours: 0, amount: 60000 }),
      item("rent", { title: "Rent", when: { from: "2026-12-28" }, hours: 0, amount: -15000 }),
    ];
    expect(worthKnowing(items, range)).not.toMatch(/\bfree\b|%|score|odds/i);
  });
});

describe("a title placed by hand loses the day it was typed with", () => {
  it.each([
    ["Mum hospital checkup tuesday 12 january", "Mum hospital checkup"],
    ["Mum hospital checkup on Tue 12 Jan", "Mum hospital checkup"],
    ["Dentist jan 12th", "Dentist"],
    ["Ravi's farewell this friday", "Ravi's farewell"],
  ])("%s", (typed, left) => expect(withoutDate(typed)).toBe(left));

  it.each(["Friend wedding in Kochi", "Sunday school fees", "Satish visits", "Wednesday Addams night", "March"])(
    "leaves words that only look like days: %s",
    (typed) => expect(withoutDate(typed).length).toBeGreaterThan(1),
  );

  it("keeps words that are not a day", () => {
    expect(withoutDate("Friend wedding in Kochi")).toBe("Friend wedding in Kochi");
    expect(withoutDate("Satish visits")).toBe("Satish visits");
  });
});

describe("an item changed by hand is the person's own", () => {
  it("one from mail becomes said and keeps its ref, so the same mail read again finds it and leaves it", () => {
    const fromMail = item("b", {
      title: "IndiGo to Goa",
      basis: { kind: "mail", note: "IndiGo booking", on: "2026-12-12", ref: "mail:pnr-q4zt8m" },
    });
    const mine = edited({ ...fromMail, title: "Goa with Ravi" });
    expect(mine.basis?.kind).toBe("said");
    expect(mine.basis?.ref).toBe("mail:pnr-q4zt8m");
  });

  it("leaves something typed as it was", () => {
    const typed = item("t", { basis: { kind: "said", note: "your sentence", on: today } });
    expect(edited(typed)).toBe(typed);
  });
});

describe("a price with no day is something to weigh, not a bill", () => {
  it("a scooter with a price waits in the tray; rent and a balance are money", () => {
    expect(isPurchase(item("s", { title: "Scooter", hours: 0, amount: -95000 }))).toBe(true);
    expect(isMoney(item("s", { title: "Scooter", hours: 0, amount: -95000 }))).toBe(false);
    expect(isMoney(item("r", { hours: 0, amount: -15000, when: { rule: { at: 1, from: today } } }))).toBe(true);
    expect(isMoney(item("b", { hours: 0, amount: 9000, have: true, when: { from: today } }))).toBe(true);
  });
});
