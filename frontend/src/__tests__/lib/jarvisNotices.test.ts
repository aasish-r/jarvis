import { describe, expect, it } from "vitest";
import { pickNotice } from "../../lib/jarvisNotices";
import type { FitnessDashboard } from "../../types/fitness";
import type { UserProfile } from "../../types/profile";

function makeDash(over: Partial<FitnessDashboard> = {}): FitnessDashboard {
  return {
    date: "2026-05-11",
    weight: null,
    kcal: {
      consumed: 1840,
      target: 2100,
      deficit_today: 260,
      deficit_week_cum: 1100,
      deficit_week_needed: 3500,
      protein_g: 90,
      carbs_g: 0,
      fat_g: 0,
      fiber_g: 0,
    },
    workout: null,
    cheat_budget: {
      meals_used: 0,
      meals_limit: 2,
      workouts_skipped_used: 0,
      workouts_skipped_limit: 1,
      week_start: "2026-05-11",
    },
    meals: [
      {
        id: "m1",
        meal_type: "lunch",
        meal_name: "x",
        total_kcal: 500,
        consumed_at_time: "13:00",
        ingredient_count: 1,
        is_cheat_meal: false,
        is_skipped: false,
      },
    ],
    workouts: [],
    ...over,
  };
}

const completeProfile: UserProfile = {
  user_id: "u1",
  sex_at_birth: "male",
  birth_year: 1990,
  height_cm: 178,
  primary_goal_id: "goal-1",
  weekly_cheat_meals_limit: 2,
  weekly_cheat_workouts_limit: 1,
  is_complete: true,
};

describe("pickNotice — §5.7 decision table", () => {
  it("profile incomplete", () => {
    const out = pickNotice(makeDash(), {
      ...completeProfile,
      is_complete: false,
    });
    expect(out).toMatch(/Set up your profile/);
  });

  it("profile complete, no weight-loss goal — under target", () => {
    const dash = makeDash({
      kcal: {
        consumed: 1840,
        target: 2100,
        deficit_today: 260,
        deficit_week_cum: 0,
        deficit_week_needed: null,
        protein_g: 90,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
    });
    const out = pickNotice(dash, { ...completeProfile, primary_goal_id: null });
    expect(out).toBe("Maintenance at 2100 kcal — 260 under today (net).");
  });

  it("profile complete, no weight-loss goal — over target", () => {
    const dash = makeDash({
      kcal: {
        consumed: 2400,
        target: 2100,
        deficit_today: -300,
        deficit_week_cum: 0,
        deficit_week_needed: null,
        protein_g: 90,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
    });
    const out = pickNotice(dash, { ...completeProfile, primary_goal_id: null });
    expect(out).toBe("Maintenance at 2100 kcal — 300 over today (net).");
  });

  it("weight-loss goal, under target today, on track", () => {
    const out = pickNotice(makeDash(), completeProfile);
    // remaining = 3500-1100=2400 → kg_off = round((2400/7700)*10)/10 = 0.3
    expect(out).toBe(
      "You're 260 kcal under today (net). 2400 more this week will put you at 0.3 kg off.",
    );
  });

  it("weight-loss goal, over target today", () => {
    const dash = makeDash({
      kcal: {
        consumed: 2400,
        target: 2100,
        deficit_today: -300,
        deficit_week_cum: 1100,
        deficit_week_needed: 3500,
        protein_g: 90,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
    });
    const out = pickNotice(dash, completeProfile);
    expect(out).toBe(
      "You're 300 kcal over today (net). Tomorrow resets — the week still has room.",
    );
  });

  it("weight-loss goal, week already at target", () => {
    const dash = makeDash({
      kcal: {
        consumed: 1840,
        target: 2100,
        deficit_today: 260,
        deficit_week_cum: 3500,
        deficit_week_needed: 3500,
        protein_g: 90,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
    });
    const out = pickNotice(dash, completeProfile);
    expect(out).toBe("You've hit this week's deficit. The rest is bonus.");
  });

  it("weight-gain goal, at or above target", () => {
    const dash = makeDash({
      kcal: {
        consumed: 2700,
        target: 2500,
        deficit_today: -200,
        deficit_week_cum: -1400,
        deficit_week_needed: -1400,
        protein_g: 120,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
    });
    const out = pickNotice(dash, {
      ...completeProfile,
      primary_goal_id: "gain-1",
    });
    expect(out).toBe("Surplus of 200 today (net) — moving toward your goal.");
  });

  it("weight-gain goal, below target", () => {
    const dash = makeDash({
      kcal: {
        consumed: 2200,
        target: 2500,
        deficit_today: 300,
        deficit_week_cum: -1400,
        deficit_week_needed: -1400,
        protein_g: 120,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
    });
    const out = pickNotice(dash, {
      ...completeProfile,
      primary_goal_id: "gain-1",
    });
    expect(out).toBe("You're 300 kcal short of your surplus today (net).");
  });

  it("empty day (no meals logged yet)", () => {
    const dash = makeDash({
      kcal: {
        consumed: 0,
        target: 2100,
        deficit_today: 2100,
        deficit_week_cum: 1100,
        deficit_week_needed: 3500,
        protein_g: 0,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
      meals: [],
    });
    const out = pickNotice(dash, completeProfile);
    expect(out).toBe("No meals yet today. What have you eaten so far?");
  });
});
