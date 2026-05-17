import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getKcalSeries: vi.fn(async () => ({
    window: "7d",
    points: [
      {
        date: "2026-05-09",
        kcal: 0,
        target: 1800,
        deficit_day: 1800,
        deficit_cum: 1800,
      },
      {
        date: "2026-05-10",
        kcal: 1500,
        target: 1800,
        deficit_day: 300,
        deficit_cum: 2100,
      },
      {
        date: "2026-05-11",
        kcal: 2400,
        target: 1800,
        deficit_day: -600,
        deficit_cum: 1500,
      },
    ],
  })),
}));

import { DietChart } from "../../components/DietChart";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("DietChart", () => {
  it("renders title, caption, bars, target line, and missing-day flag", async () => {
    render(wrap(<DietChart />));
    expect(
      await screen.findByText(/Eaten vs target this week/i),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(
        /Ate (under|over) target by \d+ kcal across the week/i,
      ),
    ).toBeInTheDocument();
    expect(screen.getByTestId("kcal-bars")).toBeInTheDocument();
    expect(screen.getByTestId("kcal-target-line")).toBeInTheDocument();
    expect(document.querySelectorAll('[data-missing="true"]').length).toBe(1);
    expect(screen.queryByTestId("kcal-deficit-cum")).not.toBeInTheDocument();
  });

  it("renders empty caption when no points", async () => {
    const { getKcalSeries } = await import("../../api/fitness");
    (
      getKcalSeries as unknown as {
        mockResolvedValueOnce: (v: unknown) => void;
      }
    ).mockResolvedValueOnce({ window: "7d", points: [] });
    render(wrap(<DietChart />));
    expect(
      await screen.findByText(/Calories show up here once you log a meal/i),
    ).toBeInTheDocument();
  });
});
