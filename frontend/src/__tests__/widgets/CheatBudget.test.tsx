import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getDashboard: vi.fn(async () => ({
    date: "2026-05-11",
    weight: null,
    kcal: {
      consumed: 0,
      target: 2100,
      deficit_today: 2100,
      deficit_week_cum: 0,
      deficit_week_needed: 3500,
      protein_g: 0,
      carbs_g: 0,
      fat_g: 0,
      fiber_g: 0,
    },
    workout: null,
    cheat_budget: {
      meals_used: 1,
      meals_limit: 2,
      workouts_skipped_used: 0,
      workouts_skipped_limit: 1,
      week_start: "2026-05-11",
    },
    meals: [],
  })),
}));

import { CheatBudget } from "../../widgets/CheatBudget";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("CheatBudget widget", () => {
  it("renders 'N of M' counts and only gold dots", async () => {
    render(wrap(<CheatBudget />));
    expect(await screen.findByText(/Cheat meals/)).toBeInTheDocument();
    expect(screen.getByText(/1 of 2/)).toBeInTheDocument();
    expect(screen.getByText(/0 of 1/)).toBeInTheDocument();
    const dots = document.querySelectorAll('[data-testid="cheat-dot"]');
    dots.forEach((d) => {
      const cls = d.getAttribute("class") ?? "";
      expect(cls).not.toMatch(/red|green/);
    });
  });
});
