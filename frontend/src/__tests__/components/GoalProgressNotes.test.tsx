import { act, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  GoalHistoryNote,
  GoalHistoryResponse,
} from "../../types/progress";

vi.mock("../../api/progress", () => ({ getGoalHistory: vi.fn() }));

import { getGoalHistory } from "../../api/progress";
import { GoalHistory } from "../../components/GoalHistory";
import { GoalProgressNotes } from "../../components/GoalProgressNotes";
import { applyEffects } from "../../lib/effects";

const older: GoalHistoryNote = {
  id: "n1",
  goal_id: "g1",
  goal_name: "Health",
  date: "2026-11-20",
  note: "Slow start",
  sentiment: 2,
};
const newer: GoalHistoryNote = {
  id: "n2",
  goal_id: "g-sub",
  goal_name: "Fitness base",
  date: "2026-12-01",
  note: "Ran twice",
  sentiment: 5,
};

let notes: GoalHistoryNote[];

function renderBoth() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <GoalHistory goalId="g1" />
      <GoalProgressNotes goalId="g1" />
    </QueryClientProvider>,
  );
  return queryClient;
}

describe("GoalProgressNotes", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 2, 23, 30));
    notes = [older, newer];
    vi.mocked(getGoalHistory).mockImplementation(async ({ start, end }) => {
      const response: GoalHistoryResponse = {
        goal_id: "g1",
        start: start!,
        end: end!,
        days: [],
        notes: [...notes],
      };
      return response;
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.clearAllMocks();
  });

  it("renders notes newest first with a felt line and the sub-goal name (AC6)", async () => {
    renderBoth();
    const items = await screen.findAllByTestId("goal-progress-note");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Ran twice");
    expect(items[0]).toHaveTextContent("Fitness base");
    expect(items[0]).toHaveTextContent("felt great · 5 of 5");
    expect(items[1]).toHaveTextContent("Slow start");
    expect(items[1]).not.toHaveTextContent("Health");
    expect(items[1]).toHaveTextContent("felt low · 2 of 5");
    expect(items[0].textContent).not.toMatch(/\p{Extended_Pictographic}/u);
    // The feed shares History's one request for this goal and month.
    expect(getGoalHistory).toHaveBeenCalledTimes(1);
    // Notes never leak into the History day panel.
    expect(
      within(screen.getByTestId("goal-history-day-panel")).queryByText(
        "Ran twice",
      ),
    ).not.toBeInTheDocument();
  });

  it("says so when there are no progress notes", async () => {
    notes = [];
    renderBoth();
    expect(
      await screen.findByText("No progress notes yet."),
    ).toBeInTheDocument();
  });

  it("shows a note added elsewhere after the progress Effect, without a reload (AC10)", async () => {
    notes = [];
    const queryClient = renderBoth();
    await screen.findByText("No progress notes yet.");

    notes = [newer];
    await act(async () => {
      await applyEffects(queryClient, ["progress"]);
    });

    expect(await screen.findByText("Ran twice")).toBeInTheDocument();
    expect(
      screen.queryByText("No progress notes yet."),
    ).not.toBeInTheDocument();
  });

  it("shows an error with a retry instead of an empty history when the read fails", async () => {
    vi.mocked(getGoalHistory).mockRejectedValue(new Error("500"));
    renderBoth();

    expect(
      await screen.findByText("Couldn't load progress notes."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Couldn't load this goal's history."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("No progress notes yet."),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Nothing done for this goal on this day."),
    ).not.toBeInTheDocument();

    notes = [newer];
    vi.mocked(getGoalHistory).mockImplementation(async ({ start, end }) => ({
      goal_id: "g1",
      start: start!,
      end: end!,
      days: [],
      notes: [...notes],
    }));
    await act(async () => {
      screen.getAllByRole("button", { name: "Try again" })[0].click();
    });

    expect(await screen.findByText("Ran twice")).toBeInTheDocument();
  });

  it("refetches when a section mounts again, so notes written without an Effect appear", async () => {
    notes = [];
    const queryClient = renderBoth();
    await screen.findByText("No progress notes yet.");
    const calls = vi.mocked(getGoalHistory).mock.calls.length;

    notes = [newer];
    render(
      <QueryClientProvider client={queryClient}>
        <GoalProgressNotes goalId="g1" />
      </QueryClientProvider>,
    );

    // Both mounted feeds share the refetched query.
    expect(await screen.findAllByText("Ran twice")).toHaveLength(2);
    expect(vi.mocked(getGoalHistory).mock.calls.length).toBeGreaterThan(calls);
  });
});
