import { describe, expect, it } from "vitest";
import { type Item, merge } from "../src/index.ts";

// Invented: a booking mail, a calendar rhythm and bank balances for Meera.
const mail = (on: string) => ({ kind: "mail" as const, note: "booking mail", on, ref: "trip-1" });
const trip = (on: string, extra: Partial<Item> = {}): Item => ({
  id: "trip",
  of: null,
  title: "Goa",
  amount: -28000,
  yes: true,
  when: { from: "2027-01-15", to: "2027-01-17" },
  basis: mail(on),
  ...extra,
});
const balance = (id: string, on: string, amount: number): Item => ({
  id,
  of: null,
  title: "In the bank",
  have: true,
  amount,
  yes: true,
  when: { from: on },
  basis: { kind: "mail", note: "bank alert", on, ref: "balance:acct-12" },
});

describe("bringing items in", () => {
  it("never doubles something read twice", () => {
    const once = merge([], [trip("2026-12-10")]);
    expect(merge(once, [trip("2026-12-10")])).toEqual(once);
  });
  it("takes the source's newer word, keeping the person's own choices", () => {
    const mine = { ...trip("2026-12-10"), of: "fun", hue: "teal" as const, yes: false };
    const [got] = merge([mine], [trip("2026-12-12", { id: "other", when: { from: "2027-01-16", to: "2027-01-18" } })]);
    expect(got).toEqual({ ...mine, when: { from: "2027-01-16", to: "2027-01-18" }, basis: mail("2026-12-12") });
  });
  it("never overwrites something the person changed", () => {
    const edited = {
      ...trip("2026-12-10"),
      title: "Goa with Ravi",
      basis: { ...mail("2026-12-10"), kind: "said" as const },
    };
    expect(merge([edited], [trip("2026-12-12")])).toEqual([edited]);
  });
  it("never lets an older reading replace a newer one", () => {
    const newer = trip("2026-12-12", { amount: -26000 });
    expect(merge([newer], [trip("2026-12-10")])).toEqual([newer]);
  });
  it("keeps the newest balance of an account, whichever order they arrive in", () => {
    const one = merge([balance("b1", "2026-12-15", 64200)], [balance("b2", "2026-12-17", 51000)]);
    expect(one).toEqual([{ ...balance("b1", "2026-12-17", 51000), id: "b1" }]);
    expect(merge(one, [balance("b3", "2026-12-16", 90000)])).toEqual(one);
  });
  it("keeps the days the person already moved or skipped in a rhythm", () => {
    const yoga = (on: string, days: string): Item => ({
      id: "yoga",
      of: null,
      title: "Yoga",
      hours: 1,
      yes: true,
      when: { rule: { days, from: "2027-01-01" } },
      basis: { kind: "calendar", note: "your calendar", on, ref: "cal-yoga" },
    });
    const kept = {
      ...yoga("2026-12-10", "-T-----"),
      when: {
        rule: { days: "-T-----", from: "2027-01-01", moved: { "2027-01-05": "2027-01-06" }, skip: ["2027-01-12"] },
      },
    };
    const [got] = merge([kept], [yoga("2026-12-14", "--W----")]);
    expect(got?.when).toEqual({
      rule: { days: "--W----", from: "2027-01-01", moved: { "2027-01-05": "2027-01-06" }, skip: ["2027-01-12"] },
    });
  });
  it("renames a new item whose id is taken, and its pieces follow", () => {
    const mine: Item = { id: "w1", of: null, title: "Shop opens", yes: true, when: { from: "2027-02-28" } };
    const theirs: Item[] = [
      {
        id: "w1",
        of: null,
        title: "Wedding",
        yes: true,
        when: { from: "2027-01-23" },
        basis: { kind: "calendar", note: "invite", on: "2026-12-12", ref: "inv-9" },
      },
      {
        id: "p1",
        of: "w1",
        title: "Fitting",
        hours: 1,
        yes: true,
        when: { from: "2027-01-20" },
        basis: { kind: "calendar", note: "invite", on: "2026-12-12", ref: "inv-10" },
      },
    ];
    const out = merge([mine], theirs);
    expect(out.map((i) => [i.id, i.of, i.title])).toEqual([
      ["w1", null, "Shop opens"],
      ["w1-2", null, "Wedding"],
      ["p1", "w1-2", "Fitting"],
    ]);
  });
  it("skips an exact copy of something with no ref", () => {
    const tea: Item = { id: "t", of: null, title: "Tea with Ravi", hours: 2, yes: true, when: { from: "2027-01-09" } };
    expect(merge([tea], [{ ...tea, id: "t2" }])).toEqual([tea]);
  });
  it("changes neither list", () => {
    const items = [trip("2026-12-10")];
    const incoming = [trip("2026-12-12", { amount: -1 })];
    const copy = structuredClone([items, incoming]);
    merge(items, incoming);
    expect([items, incoming]).toEqual(copy);
  });
});
