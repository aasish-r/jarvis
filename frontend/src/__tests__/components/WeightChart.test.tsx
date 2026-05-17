import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getWeightSeries: vi.fn(async (window: string) => ({
    window,
    points:
      window === "30d"
        ? [
            { date: "2026-04-12", weight_kg: 73.0, ma7: null },
            { date: "2026-04-19", weight_kg: 72.9, ma7: null },
            { date: "2026-05-11", weight_kg: 72.4, ma7: 72.6 },
          ]
        : [],
  })),
}));

import { WeightChart } from "../../components/WeightChart";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("WeightChart", () => {
  it("renders the raw line and an MA7 path", async () => {
    render(wrap(<WeightChart />));
    await screen.findByTestId("weight-line");
    expect(screen.getByTestId("weight-ma7")).toBeInTheDocument();
  });

  it("toggles window", async () => {
    render(wrap(<WeightChart />));
    await screen.findByTestId("weight-line");
    fireEvent.click(screen.getByRole("button", { name: /90d/i }));
    expect(
      await screen.findByText(/Weight shows up here/i),
    ).toBeInTheDocument();
  });

  it("renders 'Weight shows up here.' when no points", async () => {
    const { getWeightSeries } = await import("../../api/fitness");
    (
      getWeightSeries as unknown as {
        mockResolvedValueOnce: (value: unknown) => void;
      }
    ).mockResolvedValueOnce({ window: "30d", points: [] });
    render(wrap(<WeightChart />));
    expect(
      await screen.findByText(/Weight shows up here/i),
    ).toBeInTheDocument();
  });
});
