import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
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
  })),
}));

import { useFitnessDashboard } from "../../hooks/useFitnessDashboard";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useFitnessDashboard", () => {
  it("fetches the dashboard for the given date", async () => {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useFitnessDashboard("2026-05-11"), {
      wrapper: wrapper(qc),
    });
    await waitFor(() => expect(result.current.data?.date).toBe("2026-05-11"));
    expect(result.current.data?.kcal.target).toBe(2100);
  });
});
