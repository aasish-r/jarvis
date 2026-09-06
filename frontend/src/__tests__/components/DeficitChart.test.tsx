import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getDeficitSeries: vi.fn(async () => ({
    window: "7d",
    summary: {
      total_kcal: 1210,
      fat_kg: 0.16,
      from_diet: 540,
      from_workouts: 670,
    },
    points: [
      {
        date: "2026-05-09",
        diet_savings: 0,
        diet_surplus: 0,
        workout_burn: 0,
        net_deficit: 0,
        is_empty_day: true,
      },
      {
        date: "2026-05-10",
        diet_savings: 300,
        diet_surplus: 0,
        workout_burn: 100,
        net_deficit: 400,
        is_empty_day: false,
      },
      {
        date: "2026-05-11",
        diet_savings: 0,
        diet_surplus: 600,
        workout_burn: 100,
        net_deficit: -500,
        is_empty_day: false,
      },
    ],
  })),
}));

import { DeficitChart } from "../../components/DeficitChart";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("DeficitChart", () => {
  it("renders hero number and source breakdown chips", async () => {
    render(wrap(<DeficitChart />));
    expect(await screen.findByText("1,210")).toBeInTheDocument();
    expect(screen.getByText(/540 from eating less/)).toBeInTheDocument();
    expect(screen.getByText(/670 from activity/)).toBeInTheDocument();
    expect(screen.getByText(/0\.16 kg of fat/)).toBeInTheDocument();
  });

  it("renders zero baseline, savings stack, and below-zero red bar", async () => {
    render(wrap(<DeficitChart />));
    await screen.findByTestId("deficit-zero-line");
    expect(screen.getByTestId("deficit-savings-bars")).toBeInTheDocument();
    expect(screen.getByTestId("deficit-workout-bars")).toBeInTheDocument();
    const surplus = screen.getByTestId("deficit-surplus-bars");
    expect(surplus.querySelector("rect")).toBeTruthy();
    expect(surplus.querySelector('rect[data-surplus="true"]')).toBeTruthy();
  });

  it("renders empty caption when summary is empty", async () => {
    const { getDeficitSeries } = await import("../../api/fitness");
    (
      getDeficitSeries as unknown as {
        mockResolvedValueOnce: (v: unknown) => void;
      }
    ).mockResolvedValueOnce({
      window: "7d",
      summary: { total_kcal: 0, fat_kg: null, from_diet: 0, from_workouts: 0 },
      points: [],
    });
    render(wrap(<DeficitChart />));
    expect(
      await screen.findByText(
        /Your deficit shows up here once you start logging/i,
      ),
    ).toBeInTheDocument();
  });
});
