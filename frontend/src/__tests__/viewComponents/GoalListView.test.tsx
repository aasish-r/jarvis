import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import type { GoalListViewItem } from "../../viewComponents/GoalListView";
import type { CommitmentDayState, GoalCommitment } from "../../types/goals";
import { addDays, mondayOf, todayLocalIso } from "../../lib/dates";
import "../../viewComponents";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ToastProvider } from "../../ui";
import { deleteGoal, restoreGoal } from "../../api/goals";

vi.mock("../../api/goals", () => ({
  deleteGoal: vi.fn(async () => {}),
  restoreGoal: vi.fn(async () => {}),
}));

/** Delete is a soft delete with an Undo toast, so its host needs both providers. */
function Providers({ children }: { children: React.ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>{children}</ToastProvider>
    </QueryClientProvider>
  );
}

function renderList(
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  render(
    <Providers>
      <ViewActionsProvider value={actions}>
        <ViewComponentHost
          componentId="goals.list"
          payload={{
            goals: [
              {
                id: "g1",
                name: "Run a marathon",
                why: "Stay healthy",
                status: "active",
                life_area: "personal",
                current_value: 5,
                target_value: 42.2,
                target_unit: "km",
                deadline: "2026-10-01",
              },
            ],
          }}
        />
      </ViewActionsProvider>
    </Providers>,
  );
  return invokeAction;
}

describe("goals.list View Component", () => {
  it("renders goals from a typed payload", () => {
    render(
      <ViewComponentHost
        componentId="goals.list"
        payload={{
          goals: [
            {
              id: "g1",
              name: "Run a marathon",
              why: "Stay healthy",
              status: "active",
              life_area: "personal",
              current_value: 5,
              target_value: 42.2,
              target_unit: "km",
              deadline: "2026-10-01",
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("goals-list-view")).toHaveTextContent(
      "Run a marathon",
    );
    expect(screen.getByText("5 / 42.2 km")).toBeInTheDocument();
    expect(screen.getByText("active")).toBeInTheDocument();
  });

  it("renders an empty state", () => {
    render(
      <ViewComponentHost componentId="goals.list" payload={{ goals: [] }} />,
    );
    expect(screen.getByText(/No goals to show/i)).toBeInTheDocument();
  });

  it("declares its capability allowlist in the registry", () => {
    const def = getViewComponent("goals.list");

    expect(def?.actions?.status.capability).toBe("goals.update");
    expect(def?.actions?.delete.capability).toBe("goals.delete");
  });

  it("invokes the allowlisted status capability with the toggled status", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("goals.list", "status", {
        goal_id: "g1",
        status: "inactive",
      }),
    );
  });

  it("deletes a goal at once with an Undo toast and no confirmation, and Undo restores it (AC11)", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("goal-action-delete-g1"));

    await waitFor(() => expect(deleteGoal).toHaveBeenCalledWith("g1"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(invokeAction).not.toHaveBeenCalledWith(
      "goals.list",
      "delete",
      expect.anything(),
    );
    await waitFor(() =>
      expect(screen.queryByText("Run a marathon")).toBeNull(),
    );

    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(restoreGoal).toHaveBeenCalledWith("g1"));
    expect(await screen.findByText("Run a marathon")).toBeInTheDocument();
  });

  it("keeps the goal and says so when the delete fails (AC17)", async () => {
    vi.mocked(deleteGoal).mockRejectedValueOnce(new Error("500"));
    renderList();

    fireEvent.click(screen.getByTestId("goal-action-delete-g1"));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn’t delete Run a marathon. It is still here.",
    );
    expect(screen.getByText("Run a marathon")).toBeInTheDocument();
  });

  it("reflects a completed status change", async () => {
    renderList();

    fireEvent.click(screen.getByTestId("goal-action-status-g1"));

    expect(await screen.findByText("Activate")).toBeInTheDocument();
  });
});

// --- Goal commitments (#264) ------------------------------------------------

function weekStates(
  overrides: Partial<Record<number, CommitmentDayState>> = {},
): GoalCommitment["states"] {
  const monday = mondayOf(todayLocalIso());
  return Array.from({ length: 7 }, (_, offset) => ({
    date: addDays(monday, offset),
    state: overrides[offset] ?? "not_planned",
  }));
}

function makeCommitment(
  overrides: Partial<GoalCommitment> = {},
): GoalCommitment {
  return {
    series_id: "s1",
    goal_id: "g1",
    title: "Workout",
    cadence: "Mon, Wed, Fri",
    cadence_kind: "date_set",
    since: "2026-06-02",
    stopped_at: null,
    planned_this_week: 5,
    done_this_week: 4,
    left_this_week: 1,
    states: weekStates(),
    ...overrides,
  };
}

/** A quota row: "N times a week, any day" — no rule dates, only logged days. */
function makeQuotaCommitment(
  overrides: Partial<GoalCommitment> = {},
): GoalCommitment {
  return makeCommitment({
    cadence: "3 times a week",
    cadence_kind: "quota",
    planned_this_week: 3,
    done_this_week: 2,
    left_this_week: 1,
    states: weekStates({ 0: "done", 1: "done" }),
    ...overrides,
  });
}

function renderGoals(
  goals: GoalListViewItem[],
  options: {
    form?: "pane" | "workspace";
    onAddCommitment?: (goal: GoalListViewItem) => void;
  } = {},
) {
  return render(
    <ViewComponentHost
      componentId="goals.list"
      form={options.form ?? "pane"}
      payload={{ goals }}
      onAddCommitment={options.onAddCommitment}
    />,
  );
}

function markLabel(iso: string, word: string): string {
  const date = new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
  return `${date} · ${word}`;
}

describe("goals.list commitments", () => {
  // A fixed Wednesday keeps the week, weekday letters and today ring
  // deterministic regardless of when the suite runs.
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-10-21T12:00:00"));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders rows with the week count and omits 'left' at zero", () => {
    renderGoals([
      {
        id: "g1",
        name: "Get fit",
        status: "active",
        commitments: [
          makeCommitment({ series_id: "s1", title: "Workout" }),
          makeCommitment({
            series_id: "s2",
            title: "Read",
            planned_this_week: 3,
            done_this_week: 3,
            left_this_week: 0,
          }),
        ],
      },
    ]);

    expect(screen.getByText("Workout")).toBeInTheDocument();
    expect(screen.getByText("4 of 5 this week · 1 left")).toBeInTheDocument();
    expect(screen.getByText("3 of 3 this week")).toBeInTheDocument();
    expect(screen.queryByText(/0 left/)).not.toBeInTheDocument();
    expect(screen.getAllByText("Mon, Wed, Fri · since Jun 2")).toHaveLength(2);
  });

  it("omits the ratio when the week has no planned days", () => {
    renderGoals([
      {
        id: "g1",
        name: "Get fit",
        status: "active",
        commitments: [
          makeCommitment({
            planned_this_week: 0,
            done_this_week: 0,
            left_this_week: 0,
          }),
        ],
      },
    ]);

    expect(screen.queryByText(/this week/)).not.toBeInTheDocument();
  });

  it("lists every habit under its goal with no cap or expander", () => {
    const commitments = Array.from({ length: 5 }, (_, index) =>
      makeCommitment({ series_id: `s${index}`, title: `Habit ${index + 1}` }),
    );
    renderGoals([
      { id: "g1", name: "Be present", status: "active", commitments },
    ]);

    for (const index of [1, 2, 3, 4, 5]) {
      expect(screen.getByText(`Habit ${index}`)).toBeInTheDocument();
    }
    expect(
      screen.queryByTestId("goal-commitments-more-g1"),
    ).not.toBeInTheDocument();
  });

  it("renders one quiet line when a goal has no commitments", () => {
    renderGoals([
      { id: "g1", name: "Get fit", status: "active", commitments: [] },
    ]);

    expect(
      screen.getByText(
        /No habits yet — add a repeating practice and it will count toward this goal\./,
      ),
    ).toBeInTheDocument();
  });

  it("keeps an older payload's card unchanged when commitments are absent", () => {
    renderGoals([{ id: "g1", name: "Get fit", status: "active" }]);

    expect(screen.queryByTestId("goal-commitments-g1")).not.toBeInTheDocument();
    expect(screen.queryByText("Habits")).not.toBeInTheDocument();
  });

  it("names the sub-goal commitments a parent does not own", () => {
    renderGoals([
      { id: "g1", name: "Parent", status: "active", commitments: [] },
      {
        id: "g2",
        name: "Child one",
        parent_goal_id: "g1",
        status: "active",
        commitments: [makeCommitment({ series_id: "s2" })],
      },
      {
        id: "g3",
        name: "Child two",
        parent_goal_id: "g1",
        status: "active",
        commitments: [
          makeCommitment({ series_id: "s3" }),
          makeCommitment({ series_id: "s4" }),
        ],
      },
    ]);

    expect(
      screen.getByText("No habits of its own — 3 in sub-goals."),
    ).toBeInTheDocument();
  });

  it("keeps a completed goal's commitments and notes they keep running", () => {
    renderGoals([
      {
        id: "g1",
        name: "Run a 10k",
        status: "completed",
        commitments: [makeCommitment()],
      },
    ]);

    expect(
      screen.getByText(
        "Kept running after the goal closed — stop them any time.",
      ),
    ).toBeInTheDocument();
  });

  it("shows state only — no checkbox or tick on a commitment row", () => {
    const { container } = renderGoals([
      {
        id: "g1",
        name: "Get fit",
        status: "active",
        commitments: [makeCommitment()],
      },
    ]);

    expect(container.querySelector("input")).toBeNull();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.queryByText("✓")).not.toBeInTheDocument();
    expect(screen.queryByText("✔")).not.toBeInTheDocument();
  });

  it("adds the today ring only for done, planned, and open", () => {
    const cases: Array<[CommitmentDayState, boolean]> = [
      ["done", true],
      ["planned", true],
      ["open", true],
      ["not_planned", false],
      ["missed", false],
      ["skipped", false],
    ];

    for (const [state, ringed] of cases) {
      const { unmount } = renderGoals([
        {
          id: "g1",
          name: "Get fit",
          status: "active",
          commitments: [makeCommitment({ states: weekStates({ 2: state }) })],
        },
      ]);

      expect(document.querySelectorAll('[data-today="true"]')).toHaveLength(
        ringed ? 1 : 0,
      );
      if (ringed) {
        expect(document.querySelector('[data-today="true"]')).toHaveAttribute(
          "data-state",
          state,
        );
      }
      unmount();
    }
  });

  it("labels every trail mark with its local date and state word", () => {
    renderGoals([
      {
        id: "g1",
        name: "Get fit",
        status: "active",
        commitments: [
          makeCommitment({
            states: weekStates({
              0: "done",
              1: "planned",
              2: "open",
              3: "missed",
              4: "skipped",
            }),
          }),
        ],
      },
    ]);

    expect(screen.getByTestId("commitment-trail-s1")).toHaveTextContent(
      "MTWTFSS",
    );

    const marks = screen.getAllByRole("img");
    expect(marks).toHaveLength(7);
    for (const mark of marks) {
      expect(mark.getAttribute("title")).toBe(mark.getAttribute("aria-label"));
      expect(mark.getAttribute("aria-label")).toMatch(/ · /);
    }

    const monday = mondayOf(todayLocalIso());
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 0), "done")),
    ).toHaveAttribute("data-state", "done");
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 1), "planned")),
    ).toHaveAttribute("data-state", "planned");
    expect(
      screen.getByLabelText(
        `${markLabel(addDays(monday, 2), "still open")} · today`,
      ),
    ).toHaveAttribute("data-state", "open");
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 3), "closed quietly")),
    ).toHaveAttribute("data-state", "missed");
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 4), "skipped")),
    ).toHaveAttribute("data-state", "skipped");
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 5), "not a planned day")),
    ).toHaveAttribute("data-state", "not_planned");
  });

  it("hides the add gesture when the host provides no affordance", () => {
    renderGoals([
      { id: "g1", name: "Get fit", status: "active", commitments: [] },
    ]);

    expect(
      screen.queryByTestId("goal-add-commitment-g1"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("+ Add habit")).not.toBeInTheDocument();
  });

  it("offers the add gesture in the Workspace and passes the goal", () => {
    const onAddCommitment = vi.fn();
    renderGoals(
      [{ id: "g1", name: "Get fit", status: "active", commitments: [] }],
      { form: "workspace", onAddCommitment },
    );

    fireEvent.click(screen.getByTestId("goal-add-commitment-g1"));

    expect(onAddCommitment).toHaveBeenCalledWith(
      expect.objectContaining({ id: "g1" }),
    );
  });
});

// --- Quota commitments (#277) -----------------------------------------------
//
// A quota ("N times a week, any day") plans its target, not days: the row reads
// `2 of 3 this week`, met is `3 of 3 this week`, over-target is `4 done this
// week`, and the trail never draws a hollow ring for an unlogged day.

describe("goals.list quota commitments", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-10-21T12:00:00"));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  function renderQuota(commitment: GoalCommitment) {
    return renderGoals([
      {
        id: "g1",
        name: "Get fit",
        status: "active",
        commitments: [commitment],
      },
    ]);
  }

  it("reads the target as the plan and the completions as done", () => {
    renderQuota(makeQuotaCommitment());

    expect(screen.getByText("Workout")).toBeInTheDocument();
    expect(screen.getByText("2 of 3 this week · 1 left")).toBeInTheDocument();
    expect(
      screen.getByText("3 times a week · since Jun 2"),
    ).toBeInTheDocument();
  });

  it("reads a met week as 3 of 3 with nothing left", () => {
    renderQuota(
      makeQuotaCommitment({
        done_this_week: 3,
        left_this_week: 0,
        states: weekStates({ 0: "done", 1: "done", 2: "done" }),
      }),
    );

    expect(screen.getByText("3 of 3 this week")).toBeInTheDocument();
    expect(screen.queryByText(/left/)).not.toBeInTheDocument();
  });

  it("never inverts an over-target week into 4 of 3", () => {
    renderQuota(
      makeQuotaCommitment({
        done_this_week: 4,
        left_this_week: 0,
        states: weekStates({ 0: "done", 1: "done", 2: "done", 3: "done" }),
      }),
    );

    expect(screen.getByText("4 done this week")).toBeInTheDocument();
    expect(screen.queryByText("4 of 3 this week")).not.toBeInTheDocument();
    expect(screen.queryByText(/of 3 this week/)).not.toBeInTheDocument();
  });

  it("never draws a hollow planned ring for an unlogged quota day", () => {
    renderQuota(makeQuotaCommitment());

    const trail = screen.getByTestId("commitment-trail-s1");
    const marks = within(trail).getAllByRole("img");
    expect(marks).toHaveLength(7);
    for (const mark of marks) {
      expect(["done", "not_planned"]).toContain(
        mark.getAttribute("data-state"),
      );
    }
    expect(trail.querySelector('[data-state="planned"]')).toBeNull();
    expect(trail.querySelector('[data-state="open"]')).toBeNull();
  });

  it("labels an unlogged quota day as not logged, not as a missed plan day", () => {
    renderQuota(makeQuotaCommitment());

    const monday = mondayOf(todayLocalIso());
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 0), "done")),
    ).toHaveAttribute("data-state", "done");
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 2), "not logged")),
    ).toHaveAttribute("data-state", "not_planned");
    expect(
      screen.queryByLabelText(/not a planned day/),
    ).not.toBeInTheDocument();
  });

  it("coerces a stray planned state to a faint unlogged mark", () => {
    renderQuota(
      makeQuotaCommitment({
        // A legacy/buggy payload may still say "planned"; a quota must not ring
        // it as an obligation.
        states: weekStates({ 2: "planned" }),
      }),
    );

    const monday = mondayOf(todayLocalIso());
    expect(
      screen.getByLabelText(markLabel(addDays(monday, 2), "not logged")),
    ).toHaveAttribute("data-state", "not_planned");
  });
});

describe("goal name opens the Goals page", () => {
  function LocationProbe() {
    const location = useLocation();
    return (
      <p data-testid="location">{`${location.pathname}${location.search}`}</p>
    );
  }

  it("navigates to /goals?goal=<id> in-app and leaves the card unchanged", () => {
    const actions: ViewActions = {
      approvePending: vi.fn(async () => {}),
      rejectPending: vi.fn(async () => {}),
      undoAction: vi.fn(async () => {}),
      invokeAction: vi.fn(async () => ({ status: "executed" })),
    };
    render(
      <Providers>
        <MemoryRouter initialEntries={["/conversation"]}>
          <LocationProbe />
          <ViewActionsProvider value={actions}>
            <ViewComponentHost
              componentId="goals.list"
              payload={{
                goals: [
                  {
                    id: "g1",
                    name: "Run a marathon",
                    why: "Stay healthy",
                    status: "active",
                    commitments: [],
                  },
                ],
              }}
            />
          </ViewActionsProvider>
        </MemoryRouter>
      </Providers>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Run a marathon" }));

    expect(screen.getByTestId("location")).toHaveTextContent("/goals?goal=g1");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("active")).toBeInTheDocument();
    expect(screen.getByText("— Stay healthy")).toBeInTheDocument();
    expect(screen.getByTestId("goal-action-status-g1")).toBeInTheDocument();
    expect(screen.getByTestId("goal-action-delete-g1")).toBeInTheDocument();
    expect(screen.getByTestId("goal-commitments-g1")).toBeInTheDocument();
  });
});
