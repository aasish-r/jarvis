import { act, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  GoalHistoryDoneItem,
  GoalHistoryResponse,
} from "../../types/progress";

vi.mock("../../api/progress", () => ({ getGoalHistory: vi.fn() }));

import { getGoalHistory } from "../../api/progress";
import { GoalHistory } from "../../components/GoalHistory";
import { applyEffects } from "../../lib/effects";

const habit: GoalHistoryDoneItem = {
  kind: "habit",
  title: "Morning run",
  goal_id: "g-sub",
  goal_name: "Fitness base",
  series_id: "s1",
  task_id: null,
};
const task: GoalHistoryDoneItem = {
  kind: "task",
  title: "Book physio",
  goal_id: "g1",
  goal_name: "Health",
  series_id: null,
  task_id: "t1",
};

/** done items by date; the mock builds a full-window response from it. */
let doneByDate: Record<string, GoalHistoryDoneItem[]>;

function dates(start: string, end: string): string[] {
  const out: string[] = [];
  const cur = new Date(`${start}T12:00:00`);
  const last = new Date(`${end}T12:00:00`);
  for (; cur <= last; cur.setDate(cur.getDate() + 1)) {
    const y = cur.getFullYear();
    const m = String(cur.getMonth() + 1).padStart(2, "0");
    const d = String(cur.getDate()).padStart(2, "0");
    out.push(`${y}-${m}-${d}`);
  }
  return out;
}

function renderHistory() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <GoalHistory goalId="g1" />
    </QueryClientProvider>,
  );
  return queryClient;
}

describe("GoalHistory", () => {
  beforeEach(() => {
    // Local 23:30 on Dec 2: a UTC-derived "today" could already be Dec 3.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 2, 23, 30));
    doneByDate = { "2026-12-01": [habit] };
    vi.mocked(getGoalHistory).mockImplementation(async ({ start, end }) => {
      const response: GoalHistoryResponse = {
        goal_id: "g1",
        start: start!,
        end: end!,
        days: dates(start!, end!).map((date) => ({
          date,
          done: doneByDate[date] ?? [],
        })),
        notes: [],
      };
      return response;
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.clearAllMocks();
  });

  it("fetches the local current month and marks only past days with done items (AC4)", async () => {
    renderHistory();
    const filled = await screen.findByTestId("goal-history-day-2026-12-01");
    await vi.waitFor(() =>
      expect(filled).toHaveAttribute("data-filled", "true"),
    );
    expect(getGoalHistory).toHaveBeenCalledWith({
      goalId: "g1",
      start: "2026-12-01",
      end: "2026-12-31",
    });
    expect(getGoalHistory).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("goal-history-day-2026-12-02")).toHaveAttribute(
      "data-filled",
      "false",
    );
    expect(screen.getByTestId("goal-history-day-2026-12-02")).toHaveAttribute(
      "aria-current",
      "date",
    );
    expect(screen.getByTestId("goal-history-day-2026-12-03")).toBeDisabled();
    // Dec 1, 2026 is a Tuesday: Monday-first means one leading pad.
    expect(screen.getAllByText("M")).toHaveLength(1);
  });

  it("moves between months and refetches that month", async () => {
    renderHistory();
    await screen.findByTestId("goal-history-day-2026-12-01");
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(await screen.findByText("November 2026")).toBeInTheDocument();
    await screen.findByTestId("goal-history-day-2026-11-30");
    expect(getGoalHistory).toHaveBeenLastCalledWith({
      goalId: "g1",
      start: "2026-11-01",
      end: "2026-11-30",
    });
    expect(screen.getByTestId("goal-history-day-2026-11-30")).toBeEnabled();
  });

  it("lists what was done on the picked day, labelled, and the empty line otherwise (AC5)", async () => {
    doneByDate["2026-12-01"] = [habit, task];
    renderHistory();
    expect(
      await screen.findByText("Nothing done for this goal on this day."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("goal-history-day-2026-12-01"));
    const panel = screen.getByTestId("goal-history-day-panel");
    expect(panel).toHaveTextContent("Tuesday, December 1");
    expect(panel).toHaveTextContent("Morning run");
    expect(panel).toHaveTextContent("Habit · Fitness base");
    expect(panel).toHaveTextContent("Book physio");
    expect(screen.getByText("Task")).toBeInTheDocument();
    expect(panel).not.toHaveTextContent("Nothing done");
  });

  it("never shows progress notes in the calendar or the day panel (AC6)", async () => {
    vi.mocked(getGoalHistory).mockResolvedValue({
      goal_id: "g1",
      start: "2026-12-01",
      end: "2026-12-31",
      days: dates("2026-12-01", "2026-12-31").map((date) => ({
        date,
        done: [],
      })),
      notes: [
        {
          id: "n1",
          goal_id: "g1",
          goal_name: "Health",
          date: "2026-12-02",
          note: "A hard but good day",
          sentiment: 4,
        },
      ],
    });
    renderHistory();
    await screen.findByText("Nothing done for this goal on this day.");
    expect(screen.queryByText("A hard but good day")).not.toBeInTheDocument();
    expect(screen.queryByText(/felt/)).not.toBeInTheDocument();
  });

  it("reflects a task completed elsewhere via the tasks Effect without a reload (AC10)", async () => {
    const queryClient = renderHistory();
    await screen.findByText("Nothing done for this goal on this day.");

    doneByDate["2026-12-02"] = [task];
    await act(async () => {
      await applyEffects(queryClient, ["tasks"]);
    });

    expect(await screen.findByText("Book physio")).toBeInTheDocument();
    expect(screen.getByTestId("goal-history-day-2026-12-02")).toHaveAttribute(
      "data-filled",
      "true",
    );
    expect(
      screen.queryByText("Nothing done for this goal on this day."),
    ).not.toBeInTheDocument();
  });
});
