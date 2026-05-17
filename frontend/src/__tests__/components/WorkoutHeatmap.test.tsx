import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getHeatmap: vi.fn(async () => ({
    weeks: Array.from({ length: 12 }).map((_, w) => ({
      iso_week: `2026-W${w + 10}`,
      days: Array.from({ length: 7 }).map((_, d) => ({
        date: `2026-05-${(d + 1).toString().padStart(2, "0")}`,
        duration_minutes: w === 0 && d === 0 ? 60 : 0,
        exercise_names: [],
      })),
    })),
  })),
}));

import { WorkoutHeatmap } from "../../components/WorkoutHeatmap";

function wrap(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("WorkoutHeatmap", () => {
  it("renders 84 cells (12 × 7)", async () => {
    render(wrap(<WorkoutHeatmap />));
    await screen.findByTestId("heatmap");
    expect(
      document.querySelectorAll('[data-testid="heatmap"] rect').length,
    ).toBe(84);
  });
  it("shows empty caption when no data at all", async () => {
    // Override mock for this test
    const { getHeatmap } = await import("../../api/fitness");
    (
      getHeatmap as unknown as {
        mockResolvedValueOnce: (value: unknown) => void;
      }
    ).mockResolvedValueOnce({ weeks: [] });
    render(wrap(<WorkoutHeatmap />));
    expect(
      await screen.findByText(/Movement shows up here/i),
    ).toBeInTheDocument();
  });
});
