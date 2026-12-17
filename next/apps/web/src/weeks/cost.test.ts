import { layOut, moneySum, num, sample, weekday } from "days";
import { describe, expect, it } from "vitest";
import { everyWeekend, onWeekend, quietCost, rangeFor, verdictFor } from "./cost.ts";
import { meera } from "./demo.ts";
import { moneyLine } from "./words.ts";

const today = "2026-12-17";
const s = sample(today);
const range = rangeFor(today);

describe("every weekend at once", () => {
  const costs = everyWeekend(s.items, s.yes, range);

  it("is keyed by Saturday, and every try ends on that Sunday and starts no earlier than today", () => {
    expect(costs.size).toBeGreaterThan(10);
    for (const [sat, w] of costs) {
      expect(weekday(num(sat))).toBe(5);
      expect(num(w.to) - num(sat)).toBe(1);
      expect(w.from >= today).toBe(true);
    }
  });

  it("shows the plainest cost on Meera's best weekend: the long run moves and the shop hours go", () => {
    const w = costs.get(s.bestSaturday);
    expect(w?.moved.map((p) => p.item.id)).toContain("long");
    expect(w?.lost.map((p) => p.item.id)).toContain("hours");
  });

  it("while held, leans what a weekend would push and closes what it would land on", () => {
    const q = quietCost(costs, layOut(s.items, range), s.yes);
    expect([...q.lean.keys()].some((k) => k.startsWith("hours@"))).toBe(true);
    expect([...q.closed.keys()].some((k) => k.startsWith("dad@"))).toBe(true);
    // Its own want is never "in the way" of itself.
    expect([...q.closed.keys()].some((k) => k.startsWith("goa@"))).toBe(false);
  });
});

describe("onWeekend", () => {
  it("keeps a dated yes's length and ends it on the Sunday", () => {
    const t = onWeekend({ ...s.yes, when: { from: "2027-01-15", to: "2027-01-17" } }, "2027-01-31");
    expect(t.when).toEqual({ from: "2027-01-29", to: "2027-01-31" });
  });
  it("gives a yes with no day Friday to Sunday", () => {
    expect(onWeekend(s.yes, "2027-01-31").when).toEqual({ from: "2027-01-29", to: "2027-01-31" });
  });
});

describe("how it adds up is the same money the line speaks for", () => {
  // Meera's weeks have a balance, a pay, rent, a card bill and a usual week: every weekend's money line has parts.
  const items = meera(today);
  const goa = items.find((i) => i.id === "goa");
  if (!goa) throw new Error("no Goa in the sample");
  const costs = everyWeekend(items, goa, range);

  it("on every weekend, the parts are what the line counted and they add up to its figure", () => {
    let seen = 0;
    for (const w of costs.values()) {
      const v = verdictFor(items, w, range);
      if (!v.money) continue;
      const sum = moneySum(items, today, v.trying);
      expect(sum?.money, `money on ${w.to}`).toEqual(v.money);
      if (!sum) continue;
      seen++;
      expect(sum.parts.reduce((t, p) => t + p.effect, 0)).toBe(sum.figure);
      // The line's own figure, where it shows one, is the sum.
      const line = moneyLine(v.money) ?? "";
      const figure = /₹[\d,]+/.exec(line)?.[0];
      if (figure) expect(figure.replace(/\D/g, "")).toBe(String(Math.abs(sum.figure)));
    }
    expect(seen).toBeGreaterThan(5);
  });
});
