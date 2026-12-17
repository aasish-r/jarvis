import { layOut, num, sample, weekday } from "days";
import { describe, expect, it } from "vitest";
import { everyWeekend, onWeekend, quietCost, rangeFor } from "./cost.ts";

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
