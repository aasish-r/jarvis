import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/goals", () => ({
  listGoals: vi.fn(),
}));

vi.mock("../../api/progress", () => ({
  getTransformationCalendar: vi.fn(),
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
  it("loads the current month for an existing goal", async () => {
    const today = new Date();
    const start = `${today.getUTCFullYear()}-${String(today.getUTCMonth() + 1).padStart(2, "0")}-01`;
    const end = new Date(
      Date.UTC(today.getUTCFullYear(), today.getUTCMonth() + 1, 0),
    );
    vi.mocked(listGoals).mockResolvedValue([
      {
        id: "goal-1",
        name: "Jarvis",
        description: null,
        category: "projects",
        target_value: null,
        unit: null,
        current_value: null,
        deadline: null,
        status: "active",
        created_at: "2026-05-16T09:51:00Z",
        updated_at: "2026-05-16T09:51:00Z",
        why: "",
        parent_goal_id: null,
      },
    ]);
    vi.mocked(getTransformationCalendar).mockResolvedValue({
      goal: {
        id: "goal-1",
        name: "Jarvis",
        start_date: "2026-05-16",
        deadline: null,
      },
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

    await waitFor(() =>
      expect(getTransformationCalendar).toHaveBeenCalledWith({
        goalId: "goal-1",
        start,
        end: `${end.getUTCFullYear()}-${String(end.getUTCMonth() + 1).padStart(2, "0")}-${String(end.getUTCDate()).padStart(2, "0")}`,
      }),
    );
  });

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
    expect(screen.queryByText("Weekly reflections")).not.toBeInTheDocument();
  });
});
