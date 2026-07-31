import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/goals", () => ({
  listGoals: vi.fn(),
}));

vi.mock("../../api/progress", () => ({
  getTransformationCalendar: vi.fn(),
}));

vi.mock("../../api/weekly-summary", () => ({
  getHistory: vi.fn(async () => []),
  getByWeek: vi.fn(),
}));

import { listGoals } from "../../api/goals";
import { getTransformationCalendar } from "../../api/progress";
import { Progress } from "../../pages/Progress";

function renderProgress() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <Progress />
    </QueryClientProvider>,
  );
}

describe("Progress page", () => {
  it("shows the empty state when no active goal exists", async () => {
    vi.mocked(listGoals).mockResolvedValue([]);
    vi.mocked(getTransformationCalendar).mockResolvedValue({
      goal: null,
      fronts: [],
      summary: {
        days_with_proof: 0,
        multi_front_days: 0,
        recovery_days: 0,
        protected_focus_minutes: 0,
      },
      days: [],
      weekly_wins: [],
      recovery_notes: [],
    });

    renderProgress();

    expect(
      await screen.findByText(/Create a goal to start tracking your progress/i),
    ).toBeInTheDocument();
    expect(await screen.findByText("Weekly reflections")).toBeInTheDocument();
  });
});
