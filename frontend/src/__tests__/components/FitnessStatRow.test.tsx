import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FitnessStatRow } from "../../components/FitnessStatRow";
import type { FitnessDashboard } from "../../types/fitness";

const baseKcal: FitnessDashboard["kcal"] = {
  consumed: 1840,
  target: 2100,
  deficit_today: 260,
  deficit_week_cum: 1100,
  deficit_week_needed: 3500,
  protein_g: 90,
  carbs_g: 110,
  fat_g: 38,
  fiber_g: 12,
};
const baseBudget: FitnessDashboard["cheat_budget"] = {
  meals_used: 0,
  meals_limit: 2,
  workouts_skipped_used: 0,
  workouts_skipped_limit: 1,
  week_start: "2026-05-11",
};

describe("FitnessStatRow", () => {
  it("renders weight, calories (net), all macros, and activity burn", () => {
    render(
      <FitnessStatRow
        dashboard={{
          date: "2026-05-11",
          weight: { weight_kg: 72.4, change_7d: -0.3, ma7_kg: 72.6 },
          kcal: baseKcal,
          workout: {
            minutes_today: 45,
            calories_burned: 312,
            exercise_names: ["row"],
          },
          activity_burn: 512,
          cheat_budget: baseBudget,
          meals: [],
          workouts: [],
        }}
      />,
    );
    expect(screen.getByText("72.4 kg")).toBeInTheDocument();
    expect(screen.getByText(/1840/)).toBeInTheDocument();
    expect(screen.getByText(/2100/)).toBeInTheDocument();
    expect(screen.getByText(/260 under \(net\)/)).toBeInTheDocument();
    expect(screen.getByText("Protein 90g")).toBeInTheDocument();
    expect(screen.getByText("Carbs 110g")).toBeInTheDocument();
    expect(screen.getByText("Fat 38g")).toBeInTheDocument();
    expect(screen.getByText("Fiber 12g")).toBeInTheDocument();
    expect(screen.getByText("Activity burn")).toBeInTheDocument();
    expect(screen.getByText("512 kcal")).toBeInTheDocument();
    expect(screen.getByText(/45 min · row/)).toBeInTheDocument();
  });

  it("renders em-dashes for null fields", () => {
    render(
      <FitnessStatRow
        dashboard={{
          date: "2026-05-11",
          weight: null,
          kcal: { ...baseKcal, target: null, deficit_today: null },
          workout: null,
          activity_burn: null,
          cheat_budget: baseBudget,
          meals: [],
          workouts: [],
        }}
      />,
    );
    // Weight, calories total (target part), workout primary
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(3);
  });
});
