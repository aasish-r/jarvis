import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/goals", () => ({
  createGoal: vi.fn(),
  listGoals: vi.fn(),
  updateGoal: vi.fn(),
}));

vi.mock("../../api/tasks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/tasks")>();
  return { ...actual, parseTask: vi.fn(), createTask: vi.fn() };
});

import { listGoals } from "../../api/goals";
import { createTask, parseTask } from "../../api/tasks";
import { Goals } from "../../pages/Goals";
import type { GoalCommitment, GoalResponse } from "../../types/goals";
import type { ParsedTaskResponse, TaskResponse } from "../../types/tasks";

/** The REST list's additive commitments field (#263). */
type GoalWithCommitments = GoalResponse & { commitments?: GoalCommitment[] };

function makeGoal(
  overrides: Partial<GoalWithCommitments>,
): GoalWithCommitments {
  return {
    id: "g1",
    name: "Parent goal",
    description: null,
    why: "",
    category: null,
    target_value: null,
    current_value: null,
    unit: null,
    deadline: null,
    status: "active",
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    life_area: "personal",
    parent_goal_id: null,
    commitments: [],
    ...overrides,
  };
}

function renderGoals() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <Goals />
    </QueryClientProvider>,
  );
}

describe("Goals Workspace", () => {
  it("composes the shared goals.list View Component", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({ id: "g-inactive", name: "Inactive goal", status: "inactive" }),
    ]);

    renderGoals();

    const list = await screen.findByTestId("goals-list-view");
    expect(list).toHaveTextContent("Parent goal");
    expect(list).toHaveTextContent("Inactive goal");
  });

  it("renders nested parent/child goals in the Workspace tree", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({
        id: "g-child",
        name: "Child goal",
        parent_goal_id: "g-parent",
      }),
    ]);

    renderGoals();

    const list = await screen.findByTestId("goals-list-view");
    expect(list).toHaveTextContent("Parent goal");

    const children = screen.getByTestId("goal-children-g-parent");
    expect(children).toHaveTextContent("Child goal");
    expect(screen.getByText("Child goal").closest("ul")).toBe(children);
  });

  it("opens the heavy edit form for a goal", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Parent goal" }),
    ]);

    renderGoals();

    fireEvent.click(await screen.findByTestId("goal-action-edit-g1"));

    expect(await screen.findByDisplayValue("Parent goal")).toBeInTheDocument();
  });
});

describe("Goals commitments", () => {
  function renderPage() {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    return render(
      <QueryClientProvider client={client}>
        <Goals />
      </QueryClientProvider>,
    );
  }

  function makeParsed(
    overrides: Partial<ParsedTaskResponse> = {},
  ): ParsedTaskResponse {
    return {
      title: "Workout",
      description: null,
      priority: 3,
      due_date: null,
      scheduled_date: null,
      scheduled_time: null,
      estimated_minutes: null,
      effort_level: null,
      effort_category: null,
      goal_id: null,
      ai_reasoning: null,
      ...overrides,
    };
  }

  it("opens the habit sheet prefilled from a goal and refreshes on create", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Run a marathon" }),
    ]);
    vi.mocked(parseTask).mockResolvedValue(makeParsed());
    vi.mocked(createTask).mockResolvedValue({
      id: "t1",
      title: "Workout",
    } as TaskResponse);

    renderPage();

    fireEvent.click(await screen.findByTestId("goal-add-commitment-g1"));
    expect(screen.getByText("New habit")).toBeInTheDocument();
    expect(screen.getByTestId("habit-goal")).toHaveTextContent(
      "Run a marathon",
    );
    // Habit-shaped defaults: the repeat is armed and the goal is fixed.
    expect(
      screen.getByRole("button", { name: /How often/i }),
    ).toHaveTextContent("3 times a week");
    expect(screen.queryByLabelText(/select goal/i)).not.toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );

    const goalReadsBeforeCreate = vi.mocked(listGoals).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Create habit" }));

    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).toMatchObject({
      title: "Workout",
      goal_id: "g1",
      repeat: { cadence: "quota", period: "week", target_count: 3 },
    });
    await waitFor(() =>
      expect(vi.mocked(listGoals).mock.calls.length).toBe(
        goalReadsBeforeCreate + 1,
      ),
    );
    await waitFor(() =>
      expect(
        screen.queryByPlaceholderText(/Type naturally/i),
      ).not.toBeInTheDocument(),
    );
  });
});
