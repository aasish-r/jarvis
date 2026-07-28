import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getDashboard: vi.fn(async () => ({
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
        total_kcal: 400,
        consumed_at_time: null,
        ingredient_count: 1,
        is_cheat_meal: false,
      },
    ],
  })),
}));
vi.mock("../../api/profile", () => ({
  getProfile: vi.fn(async () => ({
    user_id: "u1",
    sex_at_birth: "male",
    birth_year: 1990,
    height_cm: 178,
    primary_goal_id: "g1",
    weekly_cheat_meals_limit: 2,
    weekly_cheat_workouts_limit: 1,
    is_complete: true,
  })),
  putProfile: vi.fn(),
}));

import { JarvisNotices } from "../../widgets/JarvisNotices";
import { getProfile } from "../../api/profile";

function wrap(children: React.ReactNode, initial = "/fitness") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}><MemoryRouter initialEntries={[initial]}>{children}</MemoryRouter></QueryClientProvider>;
}

describe("JarvisNotices widget", () => {
  it("renders the deterministic notice line", async () => {
    render(wrap(<JarvisNotices />));
    expect(
      await screen.findByText(/You're 260 kcal under today/),
    ).toBeInTheDocument();
  });

  it("hides fitness notices on non-fitness tabs", async () => {
    render(wrap(<JarvisNotices />, "/fitness?tab=issues"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText(/You're 260 kcal under today/)).not.toBeInTheDocument();
  });

  it("does not duplicate the profile setup banner on the fitness tab", async () => {
    vi.mocked(getProfile).mockResolvedValueOnce({
      user_id: "u1", sex_at_birth: "male", birth_year: 1990, height_cm: 178,
      primary_goal_id: null, weekly_cheat_meals_limit: 2, weekly_cheat_workouts_limit: 1, is_complete: false,
    });
    render(wrap(<JarvisNotices />));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText(/Set up your profile to see your daily kcal target/)).not.toBeInTheDocument();
  });
});
