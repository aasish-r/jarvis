import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { format } from "date-fns";
import type { GoalResponse } from "../../types/goals";
import type { TransformationCalendarResponse } from "../../types/progress";

vi.mock("../../api/learnings", () => ({
  listLearningEvidenceByDate: vi.fn(),
}));

vi.mock("../../api/tasks", () => ({
  listCompletedTasksByDate: vi.fn(),
}));

vi.mock("../../api/goals", () => ({
  listGoalProgress: vi.fn(),
}));

import { listLearningEvidenceByDate } from "../../api/learnings";
import { listCompletedTasksByDate } from "../../api/tasks";
import { listGoalProgress } from "../../api/goals";
import { ProgressCalendar } from "../../components/ProgressCalendar";

const goal: GoalResponse = {
  id: "goal-1",
  name: "Jarvis",
  description: null,
  why: "",
  category: "projects",
  parent_goal_id: null,
  target_value: null,
  current_value: null,
  unit: null,
  deadline: null,
  status: "active",
  created_at: "2026-05-16T09:51:00Z",
  updated_at: "2026-05-16T09:51:00Z",
};

function baseResponse(
  overrides: Partial<TransformationCalendarResponse> = {},
): TransformationCalendarResponse {
  return {
    goal: {
      id: goal.id,
      name: goal.name,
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
    ...overrides,
  };
}

function renderCalendar(response: TransformationCalendarResponse) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ProgressCalendar
        goals={[goal]}
        parentGoals={[goal]}
        currentChildren={[]}
        effectiveParentId={goal.id}
        response={response}
        loading={false}
        effectiveMonth={format(new Date(), "yyyy-MM")}
        onParentChange={vi.fn()}
        onChildChange={vi.fn()}
        onMonthChange={vi.fn()}
      />
    </QueryClientProvider>,
  );
}

/** A date in the current month so the day cell is rendered in the grid. */
function currentMonthDate(day: number): string {
  const now = new Date();
  return format(new Date(now.getFullYear(), now.getMonth(), day), "yyyy-MM-dd");
}

describe("ProgressCalendar", () => {
  beforeEach(() => {
    vi.mocked(listLearningEvidenceByDate).mockResolvedValue([]);
    vi.mocked(listCompletedTasksByDate).mockResolvedValue([]);
    vi.mocked(listGoalProgress).mockResolvedValue([]);
  });

  it("shows focus evidence instead of the empty state when only a focus session was logged", async () => {
    const date = currentMonthDate(15);
    renderCalendar(
      baseResponse({
        days: [
          {
            date,
            front_ids: [goal.id],
            quality: {
              goal_evidence: false,
              plan_integrity: false,
              focus_depth: true,
              recovery: true,
            },
            caption: "WhatsApp",
            wins: [],
            challenge: "WhatsApp",
          },
        ],
      }),
    );

    const dayButton = screen.getByRole("button", { name: "15" });
    expect(dayButton.className).toContain("bg-accent-gold");

    fireEvent.click(dayButton);

    expect(await screen.findByText("Focus session")).toBeInTheDocument();
    expect(screen.getByText("Distraction noted: WhatsApp")).toBeInTheDocument();
    expect(screen.queryByText(/No activity recorded/)).not.toBeInTheDocument();
  });

  it("surfaces a challenge when it differs from the caption", async () => {
    const date = currentMonthDate(16);
    renderCalendar(
      baseResponse({
        days: [
          {
            date,
            front_ids: [],
            quality: {
              goal_evidence: false,
              plan_integrity: true,
              focus_depth: false,
              recovery: false,
            },
            caption: "WhatsApp",
            wins: [],
            challenge: "Plan was thin",
          },
        ],
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "16" }));

    expect(await screen.findByText("Focus session")).toBeInTheDocument();
    expect(screen.getByText("Challenge: Plan was thin")).toBeInTheDocument();
  });

  it("shows focus session for goal_evidence-only days with caption", async () => {
    const date = currentMonthDate(17);
    renderCalendar(
      baseResponse({
        days: [
          {
            date,
            front_ids: [],
            quality: {
              goal_evidence: true,
              plan_integrity: false,
              focus_depth: false,
              recovery: true,
            },
            caption: "WhatsApp",
            wins: [],
            challenge: null,
          },
        ],
      }),
    );

    const dayButton = screen.getByRole("button", { name: "17" });
    expect(dayButton.className).toContain("bg-accent-gold");

    fireEvent.click(dayButton);

    expect(await screen.findByText("Focus session")).toBeInTheDocument();
    expect(screen.getByText("Distraction noted: WhatsApp")).toBeInTheDocument();
    expect(screen.queryByText(/No activity recorded/)).not.toBeInTheDocument();
  });

  it("labels the gold dot as evidence", () => {
    renderCalendar(baseResponse());
    expect(screen.getByText("Evidence logged")).toBeInTheDocument();
  });

  it("keeps the empty state for a day with no evidence", async () => {
    renderCalendar(baseResponse());
    expect(await screen.findByText(/No activity recorded/)).toBeInTheDocument();
    expect(screen.queryByText("Focus session")).not.toBeInTheDocument();
  });
});
