import { describe, expect, it } from "vitest";
import { buildDeficitSummary } from "../../lib/buildDeficitSummary";
import type { DeficitSummary } from "../../types/fitness";

function summary(over: Partial<DeficitSummary> = {}): DeficitSummary {
  return {
    total_kcal: 0,
    fat_kg: null,
    from_diet: 0,
    from_workouts: 0,
    ...over,
  };
}

describe("buildDeficitSummary", () => {
  it("formats positive deficit as 'kcal saved'", () => {
    const r = buildDeficitSummary(summary({ total_kcal: 1210, fat_kg: 0.16 }));
    expect(r.hero).toBe("1,210");
    expect(r.subtitle).toMatch(/kcal saved/i);
    expect(r.subtitle).toMatch(/0\.16 kg of fat/);
  });

  it("formats negative deficit as 'kcal over'", () => {
    const r = buildDeficitSummary(summary({ total_kcal: -300, fat_kg: null }));
    expect(r.hero).toBe("300");
    expect(r.subtitle).toMatch(/over your weekly budget/i);
    expect(r.subtitle).not.toMatch(/kg of fat/);
  });

  it("omits 'kg of fat' clause when fat_kg is null", () => {
    const r = buildDeficitSummary(summary({ total_kcal: 400 }));
    expect(r.subtitle).not.toMatch(/kg of fat/);
  });

  it("formats source breakdown chips", () => {
    const r = buildDeficitSummary(
      summary({ from_diet: 540, from_workouts: 670 }),
    );
    expect(r.fromDiet).toBe("540 from eating less");
    expect(r.fromWorkouts).toBe("670 from activity");
  });

  it("flags empty when nothing logged", () => {
    const r = buildDeficitSummary(summary());
    expect(r.empty).toBe(true);
  });
});
