import { describe, expect, it } from "vitest";
import { accept, everyWeekend, type Item, layOut, sample, tryYes } from "../src/index.ts";
import { goa, meera, range, withBalance } from "./meera.ts";

const free: Item = { ...goa("2027-01-15", "2027-01-17"), when: null, amount: undefined };

describe("every weekend at once", () => {
  it("offers each Friday-to-Sunday from today, with what it moves, takes and clashes with", () => {
    const ws = everyWeekend(meera, free, range);
    expect(ws[0]).toMatchObject({ from: "2026-12-18", to: "2026-12-20" });
    expect(ws.at(-1)).toMatchObject({ from: "2027-03-12", to: "2027-03-14" });
    const jan16 = ws.find((w) => w.from === "2027-01-15");
    expect(jan16?.moved.map((p) => p.key)).toEqual(["long@2027-01-16"]);
    expect(jan16?.lost.map((p) => p.key)).toEqual(["sat@2027-01-16"]);
    expect(ws.find((w) => w.from === "2027-01-08")?.clash.map((p) => p.item.id)).toEqual(["kiln"]);
    expect(ws.find((w) => w.from === "2027-03-05")?.headline).toBe("It fits. Nothing I know of has to move.");
  });
  it("uses the item's own length, or the one asked for, always ending on a Sunday", () => {
    const long = { ...free, when: { from: "2027-01-01", to: "2027-01-04" } };
    expect(everyWeekend(meera, long, range)[0]).toMatchObject({ from: "2026-12-17", to: "2026-12-20" });
    expect(everyWeekend(meera, free, range, 2)[0]).toMatchObject({ from: "2026-12-19", to: "2026-12-20" });
  });
  it("carries the money for each weekend", () => {
    const ws = everyWeekend(withBalance(75000), goa("2027-01-15", "2027-01-17"), range);
    expect(new Set(ws.map((w) => w.money?.kind))).toEqual(new Set(["tight"]));
  });
  it("says exactly what trying that weekend says, and can be kept as it is", () => {
    for (const w of everyWeekend(meera, goa("2027-01-15", "2027-01-17"), range)) {
      const v = tryYes(meera, w.trying, range);
      expect([w.from, w.headline, w.moved, w.lost, w.money]).toEqual([w.from, v.headline, v.moved, v.lost, v.money]);
      expect(layOut(accept(meera, w), range)).toEqual(layOut(accept(meera, v), range));
    }
  });
  it("is quick enough to run while a finger drags: 12 weekends and 60 items well under 5 ms", () => {
    const s = sample("2026-12-17");
    const items: Item[] = [...s.items, ...meera.filter((i) => i.amount != null)];
    const days = ["-T-T---", "-----S-", "M-W-F--", "------S"];
    for (let i = items.length; i < 60; i++) {
      items.push({
        id: `x${i}`,
        of: i % 3 ? "race" : "shop",
        title: `Plan ${i}`,
        hours: 1 + (i % 4),
        flex: i % 2 === 0,
        yes: true,
        when:
          i % 5 ? { rule: { days: days[i % 4] as string, from: "2026-12-17" } } : { from: `2027-01-${10 + (i % 18)}` },
      });
    }
    const r = { today: "2026-12-17", from: "2026-12-17", to: "2027-03-07" };
    const yes = { ...s.yes, amount: -20000 };
    expect(everyWeekend(items, yes, r)).toHaveLength(12);
    for (let k = 0; k < 30; k++) everyWeekend(items, yes, r);
    const times: number[] = [];
    for (let k = 0; k < 40; k++) {
      const t = performance.now();
      everyWeekend(items, yes, r);
      times.push(performance.now() - t);
    }
    times.sort((a, b) => a - b);
    expect(times[20]).toBeLessThan(5);
  });
});
