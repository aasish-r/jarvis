import { describe, expect, it } from "vitest";
import { accept, type Item, layOut, type Range, sample, tryYes } from "../src/index.ts";

// The explainer's story, with its real weekly rhythms. Figures are invented.
const range: Range = { today: "2026-12-17", from: "2026-12-14", to: "2027-02-28" };
const meera: Item[] = [
  { id: "race", of: null, title: "Half marathon", when: { from: "2027-02-21" }, yes: true },
  {
    id: "run",
    of: "race",
    title: "Run",
    hours: 1,
    flex: true,
    yes: true,
    when: { rule: { days: "-T-T---", from: "2026-12-17" } },
  },
  {
    id: "long",
    of: "race",
    title: "Long run",
    hours: 2.5,
    flex: true,
    yes: true,
    when: { rule: { days: "-----S-", from: "2027-01-02", until: "2027-02-13" } },
  },
  { id: "shop", of: null, title: "Shop opens", when: { from: "2027-02-28" }, yes: true },
  { id: "kiln", of: "shop", title: "Kiln install", when: { from: "2027-01-09", to: "2027-01-10" }, yes: true },
  {
    id: "sat",
    of: "shop",
    title: "Shop hours",
    hours: 5,
    yes: true,
    when: { rule: { days: "-----S-", from: "2027-01-16" } },
  },
  { id: "dep", of: "shop", title: "Kiln deposit", hours: 0, amount: -15000, yes: true, when: { from: "2026-12-22" } },
  { id: "gift", of: null, title: "Gift", hours: 0, amount: -6000, yes: true, when: { from: "2026-12-27" } },
  { id: "card", of: null, title: "The card bill", hours: 0, amount: -18400, yes: true, when: { from: "2026-12-28" } },
  {
    id: "sal",
    of: null,
    title: "Salary",
    hours: 0,
    amount: 92000,
    yes: true,
    when: { rule: { at: 31, from: "2026-12-01" } },
  },
  {
    id: "rent",
    of: null,
    title: "Rent",
    hours: 0,
    amount: -22000,
    yes: true,
    when: { rule: { at: 1, from: "2027-01-01" } },
  },
  { id: "save", of: "shop", title: "Set aside", hours: 0, amount: -40000, yes: true, when: { from: "2027-01-05" } },
  { id: "bal", of: null, title: "In the bank", have: true, amount: 64200, yes: true, when: { from: "2026-12-17" } },
  { id: "every", of: null, title: "Everyday", hours: 0, amount: [2100, 6800], yes: true, when: null },
];
const goa = (from: string, to: string): Item => ({
  id: "goa",
  of: null,
  title: "Goa",
  amount: -28000,
  when: { from, to },
  yes: false,
});

describe("trying a yes", () => {
  it("moves the long run, takes the shop hours and says January gets tight", () => {
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17"), range);
    expect(v.moved.map((p) => [p.item.title, p.was, p.from])).toEqual([["Long run", "2027-01-16", "2027-01-13"]]);
    expect(v.lost.map((p) => [p.item.title, p.was])).toEqual([["Shop hours", "2027-01-16"]]);
    expect(v.headline).toBe("It fits. Shop hours loses its place.");
    expect(v.money).toEqual({
      kind: "tight",
      month: "January",
      left: 26800,
      usual: [13500, 43714],
      until: "2027-01-30",
    });
  });
  it("says it is too soon when a bill would not clear", () => {
    const v = tryYes(meera, goa("2026-12-18", "2026-12-20"), range);
    expect(v.money).toEqual({ kind: "short", short: 3200, on: "2026-12-28", what: "The card bill" });
    expect(v.headline).toBe("Too soon. The card bill won’t clear.");
  });
  it("names the whole-day plan already there and moves nothing for it", () => {
    const v = tryYes(meera, goa("2027-01-08", "2027-01-10"), range);
    expect(v.headline).toBe("That’s Kiln install.");
  });
  it("shows no money for a yes without a price, and admits what it can't see", () => {
    const { amount: _, ...free } = goa("2027-01-15", "2027-01-17");
    expect(tryYes(meera, free, range).money).toBeNull();
    const poor = meera.filter((i) => i.id !== "bal");
    expect(tryYes(poor, goa("2027-01-15", "2027-01-17"), range).money).toEqual({ kind: "unseen", month: "January" });
  });
  it("never calls a blank day free", () => {
    expect(tryYes([], goa("2027-01-15", "2027-01-17"), range).headline).toBe("It fits. Nothing I know of has to move.");
  });
});

describe("keeping a yes", () => {
  it("writes the move and the loss into the rules, and the weeks then agree with the try", () => {
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17"), range);
    const after = accept(meera, v);
    const seen = layOut(after, range).pieces;
    expect(seen.find((p) => p.key === "long@2027-01-16")?.from).toBe("2027-01-13");
    expect(seen.some((p) => p.key === "sat@2027-01-16")).toBe(false);
    expect(after.find((i) => i.id === "goa")?.yes).toBe(true);
    expect(meera.find((i) => i.id === "sat")?.when).toEqual({ rule: { days: "-----S-", from: "2027-01-16" } });
  });
});

describe("the sample week", () => {
  it("always moves one thing and takes another on the suggested weekend, whatever today is", () => {
    for (const today of ["2026-12-17", "2026-12-20", "2027-01-01", "2027-02-27", "2028-02-29"]) {
      const s = sample(today);
      const sat = s.bestSaturday;
      const from = new Date(Date.parse(`${sat}T00:00Z`) - 864e5).toISOString().slice(0, 10);
      const to = new Date(Date.parse(`${sat}T00:00Z`) + 864e5).toISOString().slice(0, 10);
      const r = { today, from: today, to: "2030-01-01" };
      const v = tryYes(s.items, { ...s.yes, when: { from, to } }, r);
      expect([today, v.moved.length, v.lost.length, v.weeks.clash.length]).toEqual([today, 1, 1, 0]);
    }
  });
});
