import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getKcalSeries: vi.fn(async () => ({
    window: "7d",
    points: [
      { date: "2026-05-05", kcal: 0, target: 2100, deficit_day: 2100, deficit_cum: 2100 },
      { date: "2026-05-06", kcal: 1900, target: 2100, deficit_day: 200, deficit_cum: 2300 },
    ],
  })),
}));

import { KcalChart } from "../../components/KcalChart";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("KcalChart", () => {
  it("renders bars, dashed target line, and flags missing-data day", async () => {
    render(wrap(<KcalChart />));
    await screen.findByTestId("kcal-bars");
    expect(screen.getByTestId("kcal-target-line")).toBeInTheDocument();
    expect(screen.getByTestId("kcal-deficit-cum")).toBeInTheDocument();
    expect(document.querySelectorAll('[data-missing="true"]').length).toBe(1);
  });

  it("renders empty caption when no points", async () => {
    const { getKcalSeries } = await import("../../api/fitness");
    (getKcalSeries as unknown as { mockResolvedValueOnce: (value: unknown) => void })
      .mockResolvedValueOnce({ window: "7d", points: [] });
    render(wrap(<KcalChart />));
    expect(await screen.findByText(/Calories show up here/i)).toBeInTheDocument();
  });
});
