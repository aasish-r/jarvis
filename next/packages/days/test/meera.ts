// Meera's weeks from the explainer, with her rhythms. She, Ravi and every figure here are invented.
import type { Item, Range } from "../src/index.ts";

export const range: Range = { today: "2026-12-17", from: "2026-12-14", to: "2027-03-14" };

export const meera: Item[] = [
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
  // A usual week of everyday spending: 300 a day at the low end, about 971 at the high end.
  { id: "every", of: null, title: "Everyday", hours: 0, amount: [2100, 6800], yes: true, when: null },
];

export const goa = (from: string, to: string, extra: Partial<Item> = {}): Item => ({
  id: "goa",
  of: null,
  title: "Goa",
  amount: -28000,
  when: { from, to },
  yes: false,
  ...extra,
});

/** Meera with a different balance, to walk the money through each of its answers. */
export const withBalance = (amount: number): Item[] => meera.map((i) => (i.id === "bal" ? { ...i, amount } : i));
