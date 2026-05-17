import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FitnessStatRow } from "../../components/FitnessStatRow";
import type { FitnessDashboard } from "../../types/api";

const baseKcal: FitnessDashboard["kcal"] = {
  consumed: 1840,
  target: 2100,
  deficit_today: 260,
  deficit_week_cum: 1100,
  deficit_week_needed: 3500,
  protein_g: 90,
};
const baseBudget: FitnessDashboard["cheat_budget"] = {
  meals_used: 0,
  meals_limit: 2,
  workouts_skipped_used: 0,
  workouts_skipped_limit: 1,
  week_start: "2026-05-11",
};

describe("FitnessStatRow", () => {
  it("renders weight, kcal, protein, workout values", () => {
    render(
      <FitnessStatRow
        dashboard={{
          date: "2026-05-11",
          weight: { weight_kg: 72.4, change_7d: -0.3, ma7_kg: 72.6 },
          kcal: baseKcal,
          workout: { minutes_today: 45, exercise_names: ["row"] },
          cheat_budget: baseBudget,
          meals: [],
          workouts: [],
        }}
      />,
    );
    expect(screen.getByText("72.4 kg")).toBeInTheDocument();
    expect(screen.getByText(/1840/)).toBeInTheDocument();
    expect(screen.getByText(/2100/)).toBeInTheDocument();
    expect(screen.getByText("90 g")).toBeInTheDocument();
    expect(screen.getByText("45 min")).toBeInTheDocument();
  });

  it("renders em-dashes for null fields", () => {
    render(
      <FitnessStatRow
        dashboard={{
          date: "2026-05-11",
          weight: null,
          kcal: { ...baseKcal, target: null, deficit_today: null },
          workout: null,
          cheat_budget: baseBudget,
          meals: [],
          workouts: [],
        }}
      />,
    );
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(3);
  });
});
