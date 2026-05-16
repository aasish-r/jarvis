import { describe, expect, it } from "vitest";
import { buildDietCaption } from "../../lib/buildDietCaption";
import type { KcalPoint } from "../../types/api";

function pt(date: string, kcal: number, target: number | null): KcalPoint {
  return { date, kcal, target, deficit_day: null, deficit_cum: 0 };
}

describe("buildDietCaption", () => {
  it("reports the running under-target sum across the window", () => {
    const points = [
      pt("2026-05-09", 1500, 2000),
      pt("2026-05-10", 1700, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.text).toMatch(/under target by 800 kcal/i);
  });

  it("reports over-target when the running sum is negative", () => {
    const points = [
      pt("2026-05-09", 2400, 2000),
      pt("2026-05-10", 2200, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.text).toMatch(/over target by 600 kcal/i);
  });

  it("appends the worst-day aside when any single day crossed the target", () => {
    const points = [
      pt("2026-05-09", 1500, 2000),
      pt("2026-05-10", 2400, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.aside).toMatch(/Sun went over by 400/i);
  });

  it("omits the aside when no day crossed the target", () => {
    const points = [
      pt("2026-05-09", 1500, 2000),
      pt("2026-05-10", 1700, 2000),
    ];
    const c = buildDietCaption(points);
    expect(c.aside).toBe("");
  });

  it("returns the empty caption when no points", () => {
    const c = buildDietCaption([]);
    expect(c.empty).toBe(true);
    expect(c.text).toMatch(/Calories show up here once you log a meal/i);
  });

  it("returns the empty caption when all points have kcal=0", () => {
    const points = [pt("2026-05-09", 0, 2000), pt("2026-05-10", 0, 2000)];
    const c = buildDietCaption(points);
    expect(c.empty).toBe(true);
  });
});
