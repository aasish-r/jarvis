import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getDashboard: vi.fn(async () => ({
    date: "2026-05-11",
    weight: { weight_kg: 72.4, change_7d: -0.3, ma7_kg: 72.6 },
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
    workout: { minutes_today: 0, calories_burned: 0, exercise_names: [] },
    cheat_budget: {
      meals_used: 0,
      meals_limit: 2,
      workouts_skipped_used: 0,
      workouts_skipped_limit: 1,
      week_start: "2026-05-11",
    },
    meals: [],
    workouts: [],
  })),
  getWeightSeries: vi.fn(async () => ({ window: "30d", points: [] })),
  getKcalSeries: vi.fn(async () => ({ window: "7d", points: [] })),
  getDeficitSeries: vi.fn(async () => ({
    window: "7d",
    summary: { total_kcal: 0, fat_kg: null, from_diet: 0, from_workouts: 0 },
    points: [],
  })),
  getHeatmap: vi.fn(async () => ({ weeks: [] })),
  getMeals: vi.fn(async () => ({ meals: [] })),
  postCapture: vi.fn(),
}));
vi.mock("../../api/profile", () => ({
  getProfile: vi.fn(async () => ({
    user_id: "u1",
    sex_at_birth: "male",
    birth_year: 1990,
    height_cm: 178,
    primary_goal_id: null,
    weekly_cheat_meals_limit: 2,
    weekly_cheat_workouts_limit: 1,
    is_complete: true,
  })),
  putProfile: vi.fn(),
}));

import { Fitness } from "../../pages/Fitness";

function wrap(initial = "/fitness") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initial]}>
        <Fitness />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("Fitness page", () => {
  it("renders the Physical tab by default with stat row + capture box", async () => {
    render(wrap());
    expect(await screen.findByText("Fitness")).toBeInTheDocument();
    expect(
      screen.getByPlaceholderText(/log a meal, weight, workout/i),
    ).toBeInTheDocument();
    expect(await screen.findByText(/72.4 kg/)).toBeInTheDocument();
  });

  it("renders the Mental placeholder when ?tab=mental", async () => {
    render(wrap("/fitness?tab=mental"));
    expect(await screen.findByText(/Coming soon/i)).toBeInTheDocument();
  });
});
