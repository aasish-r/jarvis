import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { addDays, format, parseISO } from "date-fns";
import type { CommitmentDayState, GoalResponse } from "../../types/goals";
import type {
  ProgressCommitment,
  TransformationCalendarResponse,
} from "../../types/progress";
import type { TaskResponse } from "../../types/tasks";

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

function renderCalendar(
  response: TransformationCalendarResponse,
  overrides: {
    goals?: GoalResponse[];
    parentGoals?: GoalResponse[];
    currentChildren?: GoalResponse[];
  } = {},
) {
  const {
    goals = [goal],
    parentGoals = [goal],
    currentChildren = [],
  } = overrides;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ProgressCalendar
        goals={goals}
        parentGoals={parentGoals}
        currentChildren={currentChildren}
        effectiveParentId={goals[0]?.id ?? null}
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

function todayDate(): string {
  return format(new Date(), "yyyy-MM-dd");
}

function stateFor(
  date: string,
  state: CommitmentDayState,
): ProgressCommitment["states"][number] {
  return { date, state };
}

function commitment(
  overrides: Partial<ProgressCommitment> & Pick<ProgressCommitment, "states">,
): ProgressCommitment {
  return {
    series_id: "series-1",
    goal_id: goal.id,
    title: "Commitment",
    cadence: "Mon, Wed, Fri",
    cadence_kind: "date_set",
    planned_this_week: 3,
    done_this_week: 1,
    stopped_at: null,
    ...overrides,
  };
}

const parent: GoalResponse = {
  ...goal,
  id: "parent-1",
  name: "Become an ML engineer",
};

const childA: GoalResponse = {
  ...goal,
  id: "child-a",
  name: "Finish the RL course",
  parent_goal_id: parent.id,
};

const childB: GoalResponse = {
  ...goal,
  id: "child-b",
  name: "Get fit",
  parent_goal_id: parent.id,
};

const childC: GoalResponse = {
  ...goal,
  id: "child-c",
  name: "Read every night",
  parent_goal_id: parent.id,
};

const completedTask: TaskResponse = {
  id: "task-1",
  user_id: "user-1",
  reference_number: 1,
  title: "Buy lifting shoes",
  description: null,
  priority: 2,
  status: "done",
  due_date: null,
  goal_id: goal.id,
  source_id: null,
  ai_reasoning: null,
  estimated_minutes: null,
  effort_level: null,
  effort_category: null,
  scheduled_date: todayDate(),
  scheduled_time: null,
  completed_at: null,
  deferred_count: 0,
  sort_rank: 0,
  comment_count: 0,
  created_at: "2026-05-16T09:51:00Z",
  updated_at: "2026-05-16T09:51:00Z",
};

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

  it("lists the selected day's commitments with an honest state each", async () => {
    const today = todayDate();
    const nextDate = format(addDays(parseISO(today), 2), "yyyy-MM-dd");
    const nextWeekday = format(parseISO(nextDate), "EEE");

    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            series_id: "s-done",
            title: "Study 1 lecture",
            states: [stateFor(today, "done")],
          }),
          commitment({
            series_id: "s-open",
            title: "Workout",
            states: [stateFor(today, "open")],
          }),
          commitment({
            series_id: "s-not-planned",
            title: "Review flashcards",
            cadence: "Mon, Wed, Fri",
            states: [
              stateFor(today, "not_planned"),
              stateFor(nextDate, "planned"),
            ],
          }),
          commitment({
            series_id: "s-missed",
            title: "Read a chapter",
            states: [stateFor(today, "missed")],
          }),
          commitment({
            series_id: "s-skipped",
            title: "Walk outside",
            states: [stateFor(today, "skipped")],
          }),
          commitment({
            series_id: "s-planned",
            title: "Plan tomorrow",
            states: [stateFor(today, "planned")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(screen.getByText("Study 1 lecture")).toBeInTheDocument();
    expect(screen.getByText("done")).toBeInTheDocument();
    expect(screen.getByText("still open")).toBeInTheDocument();
    expect(
      screen.getByText(
        `not a repeat day · Mon, Wed, Fri · next ${nextWeekday}`,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("closed quietly after 2 days")).toBeInTheDocument();
    expect(screen.getByText("skipped by you")).toBeInTheDocument();
    expect(screen.getByText("planned")).toBeInTheDocument();
    expect(screen.queryByText(/not done/i)).not.toBeInTheDocument();
  });

  it("uses the selected day's state, not the first state in the window", async () => {
    const today = todayDate();
    const otherDay =
      new Date().getDate() === 15 ? currentMonthDate(16) : currentMonthDate(15);

    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Study 1 lecture",
            states: [stateFor(today, "done"), stateFor(otherDay, "open")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("done")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", {
        name: String(Number(otherDay.slice(-2))),
      }),
    );

    expect(await screen.findByText("still open")).toBeInTheDocument();
    expect(screen.queryByText("done")).not.toBeInTheDocument();
  });

  it("groups a parent goal's commitments by sub-goal and caps at two groups", async () => {
    const today = todayDate();

    renderCalendar(
      baseResponse({
        goal: {
          id: parent.id,
          name: parent.name,
          start_date: "2026-05-16",
          deadline: null,
        },
        fronts: [
          { id: childA.id, name: childA.name, icon: "🎯" },
          { id: childB.id, name: childB.name, icon: "🎯" },
          { id: childC.id, name: childC.name, icon: "🎯" },
        ],
        commitments: [
          commitment({
            series_id: "s-a",
            goal_id: childA.id,
            title: "Study 1 lecture",
            states: [stateFor(today, "done")],
          }),
          commitment({
            series_id: "s-b",
            goal_id: childB.id,
            title: "Gym",
            states: [stateFor(today, "open")],
          }),
          commitment({
            series_id: "s-c",
            goal_id: childC.id,
            title: "Read nightly",
            states: [stateFor(today, "planned")],
          }),
        ],
      }),
      { goals: [parent], parentGoals: [parent] },
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(screen.getByText("Finish the RL course")).toBeInTheDocument();
    expect(screen.getByText("Get fit")).toBeInTheDocument();
    expect(screen.getByText("Study 1 lecture")).toBeInTheDocument();
    expect(screen.getByText("Gym")).toBeInTheDocument();
    expect(screen.queryByText("Read every night")).not.toBeInTheDocument();
    expect(screen.queryByText("Read nightly")).not.toBeInTheDocument();
    expect(screen.getByText("…and 1 more sub-goal")).toBeInTheDocument();
  });

  it("puts a parent goal's own commitments in their own group", async () => {
    const today = todayDate();

    renderCalendar(
      baseResponse({
        goal: {
          id: parent.id,
          name: parent.name,
          start_date: "2026-05-16",
          deadline: null,
        },
        fronts: [{ id: childA.id, name: childA.name, icon: "🎯" }],
        commitments: [
          commitment({
            series_id: "s-child",
            goal_id: childA.id,
            title: "Study 1 lecture",
            states: [stateFor(today, "done")],
          }),
          commitment({
            series_id: "s-parent",
            goal_id: parent.id,
            title: "Weekly review",
            states: [stateFor(today, "open")],
          }),
        ],
      }),
      // An empty parentGoals keeps the goal name out of the selector, so the
      // group label can be asserted unambiguously.
      { goals: [parent, childA], parentGoals: [] },
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(screen.getByText(parent.name)).toBeInTheDocument();
    expect(screen.getByText("Finish the RL course")).toBeInTheDocument();
    expect(screen.getByText("Weekly review")).toBeInTheDocument();
    expect(screen.getByText("Study 1 lecture")).toBeInTheDocument();
  });

  it("shows no group labels when a single child goal is selected", async () => {
    const today = todayDate();

    renderCalendar(
      baseResponse({
        goal: {
          id: childA.id,
          name: childA.name,
          start_date: "2026-05-16",
          deadline: null,
        },
        fronts: [{ id: childA.id, name: childA.name, icon: "🎯" }],
        commitments: [
          commitment({
            goal_id: childA.id,
            title: "Study 1 lecture",
            states: [stateFor(today, "done")],
          }),
        ],
      }),
      { goals: [childA], parentGoals: [parent] },
    );

    expect(await screen.findByText("Study 1 lecture")).toBeInTheDocument();
    expect(screen.queryByText("Finish the RL course")).not.toBeInTheDocument();
  });

  it("keeps Habits above Completed tasks", async () => {
    const today = todayDate();
    vi.mocked(listCompletedTasksByDate).mockResolvedValue([completedTask]);

    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Study 1 lecture",
            states: [stateFor(today, "done")],
          }),
        ],
      }),
    );

    const commitmentsHeading = await screen.findByText("Habits");
    const completedHeading = await screen.findByText("Completed tasks");
    expect(
      commitmentsHeading.compareDocumentPosition(completedHeading) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("omits the section entirely when the goal has no commitments", async () => {
    renderCalendar(baseResponse());

    expect(await screen.findByText(/No activity recorded/)).toBeInTheDocument();
    expect(screen.queryByText("Habits")).not.toBeInTheDocument();
  });

  it("does not show the empty state on a commitments-only day", async () => {
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Study 1 lecture",
            states: [stateFor(todayDate(), "done")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(screen.queryByText(/No activity recorded/)).not.toBeInTheDocument();
  });
});

// --- Quota commitments (#277) -----------------------------------------------
//
// A quota's day detail says `done` or `not done · 2 of 3 this week`; it never
// borrows the fixed-day copy and never inverts an over-target ratio.

describe("ProgressCalendar quota commitments", () => {
  beforeEach(() => {
    vi.mocked(listLearningEvidenceByDate).mockResolvedValue([]);
    vi.mocked(listCompletedTasksByDate).mockResolvedValue([]);
    vi.mocked(listGoalProgress).mockResolvedValue([]);
  });

  it("words a not-done quota day with the week's count", async () => {
    const today = todayDate();
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            series_id: "s-quota",
            title: "Workout",
            cadence: "3 times a week",
            cadence_kind: "quota",
            planned_this_week: 3,
            done_this_week: 2,
            states: [stateFor(today, "not_planned")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(screen.getByText("not done · 2 of 3 this week")).toBeInTheDocument();
    expect(screen.queryByText(/not a repeat day/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Mon, Wed, Fri/)).not.toBeInTheDocument();
  });

  it("words a done quota day simply as done", async () => {
    const today = todayDate();
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Workout",
            cadence: "3 times a week",
            cadence_kind: "quota",
            planned_this_week: 3,
            done_this_week: 3,
            states: [stateFor(today, "done")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("done")).toBeInTheDocument();
    expect(screen.queryByText(/not done/)).not.toBeInTheDocument();
  });

  it("never words an over-target quota as 4 of 3", async () => {
    const today = todayDate();
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Workout",
            cadence: "3 times a week",
            cadence_kind: "quota",
            planned_this_week: 3,
            done_this_week: 4,
            states: [stateFor(today, "not_planned")],
          }),
        ],
      }),
    );

    expect(
      await screen.findByText("not done · 4 done this week"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/4 of 3/)).not.toBeInTheDocument();
  });

  it("words a monthly quota with its month, never its week", async () => {
    const today = todayDate();
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Deep clean",
            cadence: "3 times a month",
            cadence_kind: "quota",
            period: "month",
            planned_this_week: 3,
            done_this_week: 2,
            states: [stateFor(today, "not_planned")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(
      screen.getByText("not done · 2 of 3 this month"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/this week/)).not.toBeInTheDocument();
  });

  it("keeps the Missed evidence a closed day left behind", async () => {
    const today = todayDate();
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Meditate",
            cadence: "Daily",
            cadence_kind: "date_set",
            states: [stateFor(today, "missed")],
          }),
        ],
      }),
    );

    expect(await screen.findByText("Habits")).toBeInTheDocument();
    expect(screen.getByText("closed quietly after 2 days")).toBeInTheDocument();
  });

  it("keeps fixed-day copy for a date-set commitment", async () => {
    const today = todayDate();
    renderCalendar(
      baseResponse({
        commitments: [
          commitment({
            title: "Study 1 lecture",
            cadence: "Mon, Wed, Fri",
            cadence_kind: "date_set",
            states: [stateFor(today, "not_planned")],
          }),
        ],
      }),
    );

    expect(
      await screen.findByText("not a repeat day · Mon, Wed, Fri"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/not done/)).not.toBeInTheDocument();
  });
});
