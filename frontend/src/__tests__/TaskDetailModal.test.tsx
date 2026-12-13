import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { GoalResponse } from "../types/goals";
import type { FinanceTaskBudget } from "../types/finance";
import type { TaskEvent, TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  updateTask: vi.fn(),
  updateTaskSeries: vi.fn(),
  getTaskEvents: vi.fn(),
  completeTask: vi.fn(),
  startTask: vi.fn(),
  scheduleTask: vi.fn(),
  deferTask: vi.fn(),
  skipTask: vi.fn(),
  deleteTask: vi.fn(),
  restoreTask: vi.fn(),
}));

vi.mock("../hooks/useGoals", () => ({
  useGoals: vi.fn(),
}));

vi.mock("../api/comments", () => ({
  listComments: vi.fn().mockResolvedValue([]),
}));

vi.mock("../api/finance");

import {
  completeTask,
  deferTask,
  deleteTask,
  restoreTask,
  getTaskEvents,
  scheduleTask,
  skipTask,
  startTask,
  updateTask,
} from "../api/tasks";
import { fetchOverview, getTaskBudget } from "../api/finance";
import { useGoals } from "../hooks/useGoals";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { ConfirmProvider, ToastProvider } from "../ui";

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Sample task",
    description: null,
    priority: 3,
    status: "scheduled",
    due_date: null,
    goal_id: null,
    life_area: "personal",
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    comment_count: 0,
    sort_rank: 1000,
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

function makeGoal(overrides: Partial<GoalResponse> = {}): GoalResponse {
  return {
    id: "g-" + Math.random().toString(36).slice(2),
    name: "A goal",
    description: null,
    why: "",
    category: null,
    life_area: "personal",
    target_value: null,
    current_value: null,
    unit: null,
    deadline: null,
    status: "active",
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

function makeBudget(
  overrides: Partial<FinanceTaskBudget> = {},
): FinanceTaskBudget {
  return {
    task_id: "task-1",
    planned_minor: null,
    actual_minor: 0,
    variance_minor: null,
    planned_head_id: null,
    linked_expenses: [],
    ...overrides,
  };
}

function renderModal(task: TaskResponse) {
  const onClose = vi.fn();
  const onUpdate = vi.fn();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const utils = render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ConfirmProvider>
          <TaskDetailModal task={task} onClose={onClose} onUpdate={onUpdate} />
        </ConfirmProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { ...utils, onClose, onUpdate };
}

// The Money section reads the finance-owned task budget on every open; the
// default here is "no plan, nothing linked" so the task-detail tests that do
// not care about money stay quiet.
beforeEach(() => {
  vi.mocked(getTaskBudget).mockReset().mockResolvedValue(makeBudget());
  vi.mocked(fetchOverview)
    .mockReset()
    .mockResolvedValue({
      available_minor: 12_956_100,
      currency: "INR",
      window: { start: "2026-10-30", end: "2026-11-29" },
      components: {
        money_on_hand_minor: 18_450_000,
        card_dues_minor: 1_840_000,
        bills_due_minor: 2_453_900,
        planned_task_costs_minor: 200_000,
        buffer_minor: 1_000_000,
      },
      accounts: [],
      bills: [],
      planned_tasks: [],
      month: { month: "2026-10", total_minor: 0, one_off_minor: 0 },
    });
});

describe("TaskDetailModal click-to-edit", () => {
  beforeEach(() => {
    vi.mocked(updateTask).mockReset();
    vi.mocked(getTaskEvents)
      .mockReset()
      .mockResolvedValue([] as TaskEvent[]);
    vi.mocked(completeTask).mockReset();
    vi.mocked(startTask).mockReset();
    vi.mocked(scheduleTask).mockReset();
    vi.mocked(deferTask).mockReset();
    vi.mocked(skipTask).mockReset();
    vi.mocked(deleteTask).mockReset();
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [
          makeGoal({ id: "g1", name: "Marathon", life_area: "work" }),
          makeGoal({ id: "g2", name: "Home", life_area: "personal" }),
        ],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
    vi.mocked(updateTask).mockResolvedValue(makeTask());
  });

  it("shows the task reference", () => {
    renderModal(makeTask({ reference_number: 4827 }));
    expect(screen.getByText("#4827")).toBeInTheDocument();
  });

  it("clicking the title swaps it for an input; Enter calls updateTask with the new title and modal stays open", async () => {
    const { onClose } = renderModal(makeTask({ title: "Old title" }));
    fireEvent.click(screen.getByText("Old title"));
    const input = screen.getByDisplayValue("Old title") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "New title" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        title: "New title",
      }),
    );
    expect(onClose).not.toHaveBeenCalled();
  });

  it("clicking the Priority cell renders a CyclePill that cycles 1→2 and calls updateTask", async () => {
    renderModal(makeTask({ priority: 1 }));
    fireEvent.click(screen.getByLabelText(/edit priority/i));
    // CyclePill displays "P1" and clicking cycles to P2
    const pill = await screen.findByTitle("Click to cycle");
    expect(pill.textContent).toBe("P1");
    fireEvent.click(pill);
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", { priority: 2 }),
    );
  });

  it("clicking the Estimate cell renders a numeric input; typing 45 and blurring calls updateTask", async () => {
    renderModal(makeTask({ estimated_minutes: null }));
    fireEvent.click(screen.getByLabelText(/edit estimate/i));
    const pill = await screen.findByPlaceholderText("min");
    fireEvent.change(pill, { target: { value: "45" } });
    fireEvent.blur(pill);
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        estimated_minutes: 45,
      }),
    );
  });

  it("clicking the Due date cell renders a date input; selecting a date and blurring calls updateTask", async () => {
    renderModal(makeTask({ due_date: null }));
    fireEvent.click(screen.getByLabelText(/edit due date/i));
    const input = (await screen.findByLabelText(
      /due date input/i,
    )) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "2026-06-01" } });
    fireEvent.blur(input);
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        due_date: "2026-06-01",
      }),
    );
  });

  it("editing the scheduled time and blurring calls updateTask and shows the new time", async () => {
    renderModal(makeTask({ scheduled_time: "09:00:00" }));
    fireEvent.click(screen.getByLabelText(/edit scheduled time/i));
    const input = (await screen.findByLabelText(
      /scheduled time input/i,
    )) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "10:30" } });
    fireEvent.blur(input);
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        scheduled_time: "10:30",
      }),
    );
    // Re-opening the editor must show the updated time, not the stale one.
    fireEvent.click(screen.getByLabelText(/edit scheduled time/i));
    expect(await screen.findByDisplayValue("10:30")).toBeInTheDocument();
  });

  it("editing the scheduled time and pressing Enter calls updateTask", async () => {
    renderModal(makeTask({ scheduled_time: "09:00:00" }));
    fireEvent.click(screen.getByLabelText(/edit scheduled time/i));
    const input = (await screen.findByLabelText(
      /scheduled time input/i,
    )) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "10:30" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        scheduled_time: "10:30",
      }),
    );
  });

  it("clicking the Goal cell renders a GoalSelectPill; selecting None calls updateTask with goal_id null", async () => {
    renderModal(makeTask({ goal_id: "g1" }));
    fireEvent.click(screen.getByLabelText(/edit goal/i));
    const trigger = await screen.findByLabelText(/select goal/i);
    fireEvent.click(trigger);
    fireEvent.click(screen.getByText("None"));
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        goal_id: null,
        life_area: "personal",
      }),
    );
  });

  it("defaults life area from the selected goal and keeps a manual override", async () => {
    renderModal(makeTask({ goal_id: null, life_area: "personal" }));

    fireEvent.click(screen.getByRole("button", { name: "Personal" }));
    fireEvent.click(screen.getByText("Work"));
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", { life_area: "work" }),
    );

    fireEvent.click(screen.getByLabelText(/edit goal/i));
    const trigger = await screen.findByLabelText(/select goal/i);
    fireEvent.click(trigger);
    fireEvent.click(screen.getByText("Marathon"));
    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", { goal_id: "g1" }),
    );
  });

  it("only one field is in edit mode at a time (single-active invariant)", async () => {
    renderModal(makeTask({ title: "First" }));
    fireEvent.click(screen.getByText("First"));
    expect(screen.getByDisplayValue("First")).toBeInTheDocument();
    // Now click another editable cell — title's input should disappear.
    fireEvent.click(screen.getByLabelText(/edit estimate/i));
    expect(screen.queryByDisplayValue("First")).not.toBeInTheDocument();
  });

  it("when updateTask rejects, error message renders and optimistic value reverts", async () => {
    vi.mocked(updateTask).mockRejectedValueOnce(new Error("boom"));
    renderModal(makeTask({ priority: 1 }));
    fireEvent.click(screen.getByLabelText(/edit priority/i));
    const pill = await screen.findByTitle("Click to cycle");
    fireEvent.click(pill); // cycle 1 -> 2 -> updateTask rejects
    await waitFor(() =>
      expect(
        screen.getByText("Could not save changes. Please try again."),
      ).toBeInTheDocument(),
    );
    // Reverted: re-open priority and confirm pill text shows P1 again
    fireEvent.click(screen.getByLabelText(/edit priority/i));
    const pill2 = await screen.findByTitle("Click to cycle");
    expect(pill2.textContent).toBe("P1");
  });
});

describe("TaskDetailModal has no resolution workflow", () => {
  it("offers no Resolve button for a scheduled task", () => {
    renderModal(
      makeTask({ scheduled_date: "2026-05-01", scheduled_time: "10:00" }),
    );

    expect(screen.queryByRole("button", { name: /resolve/i })).toBeNull();
  });
});

describe("TaskDetailModal money section", () => {
  it("renders planned versus actual, the variance and the linked expenses from the finance read", async () => {
    vi.mocked(getTaskBudget).mockResolvedValue(
      makeBudget({
        planned_minor: 200000,
        actual_minor: 300000,
        variance_minor: 100000,
        linked_expenses: [
          {
            id: "exp-1",
            occurred_on: "2026-10-26",
            merchant: "Car service invoice",
            my_share_minor: 300000,
            direction: "expense",
          },
        ],
      }),
    );

    renderModal(
      makeTask({ title: "Car servicing", scheduled_date: "2026-11-02" }),
    );

    expect(await screen.findByText("₹2,000")).toBeInTheDocument();
    expect(screen.getByText("₹1,000 over")).toBeInTheDocument();
    const linked = screen.getByTestId("linked-expense-exp-1");
    expect(within(linked).getByText("Car service invoice")).toBeInTheDocument();
    expect(within(linked).getByText("₹3,000")).toBeInTheDocument();
    expect(getTaskBudget).toHaveBeenCalledWith("task-1");
  });

  it("shows only the add affordance when the task has no plan and nothing linked", async () => {
    renderModal(makeTask({ title: "Renew bike insurance" }));

    expect(await screen.findByTestId("set-planned-cost")).toHaveTextContent(
      "Set planned cost",
    );
    expect(screen.queryByTestId("task-money-variance")).not.toBeInTheDocument();
    expect(screen.getByText("No money on this task yet.")).toBeInTheDocument();
  });
});

describe("TaskDetailModal delete", () => {
  beforeEach(() => {
    vi.mocked(getTaskEvents)
      .mockReset()
      .mockResolvedValue([] as TaskEvent[]);
    vi.mocked(deleteTask).mockReset().mockResolvedValue(undefined);
    vi.mocked(restoreTask)
      .mockReset()
      .mockResolvedValue({} as TaskResponse);
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  it("deletes at once with no confirmation and offers an Undo that restores it", async () => {
    const { onClose, onUpdate } = renderModal(makeTask({ title: "Old chore" }));

    fireEvent.click(screen.getByRole("button", { name: "Delete task" }));

    await waitFor(() => expect(deleteTask).toHaveBeenCalledWith("task-1"));
    expect(screen.queryByRole("dialog", { name: "Delete task" })).toBeNull();
    expect(onClose).toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(restoreTask).toHaveBeenCalledWith("task-1"));
    await waitFor(() => expect(onUpdate).toHaveBeenCalledTimes(2));
  });
});
