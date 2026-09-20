import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getDashboard: vi.fn(async () => ({
    date: "2026-05-11",
    weight: { weight_kg: 72.4, change_7d: -0.3, ma7_kg: 72.6 },
    kcal: {
      consumed: 1840,
      target: 2100,
      deficit_today: 260,
      deficit_week_cum: 1100,
      deficit_week_needed: 3500,
      protein_g: 90,
      carbs_g: 0,
      fat_g: 0,
      fiber_g: 0,
    },
    workout: { minutes_today: 0, calories_burned: 0, exercise_names: [] },
    cheat_budget: {
      meals_used: 0,
      meals_limit: 2,
      workouts_skipped_used: 0,
      workouts_skipped_limit: 1,
      week_start: "2026-05-11",
    },
    meals: [],
    workouts: [],
  })),
  getWeightSeries: vi.fn(async () => ({ window: "30d", points: [] })),
  getKcalSeries: vi.fn(async () => ({ window: "7d", points: [] })),
  getFitnessDays: vi.fn(async () => ({ days: [] })),
  getDeficitSeries: vi.fn(async () => ({
    window: "7d",
    summary: { total_kcal: 0, fat_kg: null, from_diet: 0, from_workouts: 0 },
    points: [],
  })),
  getHeatmap: vi.fn(async () => ({ weeks: [] })),
  getMeals: vi.fn(async () => ({ meals: [] })),
  postCapture: vi.fn(),
}));
vi.mock("../../api/mental", () => ({
  getMentalFocusDashboard: vi.fn(async () => ({
    date: "2026-06-27",
    stats: {
      planned_focus_minutes: 240,
      actual_focus_minutes: 200,
      quality_score: 4.1,
      distraction_opens: 24,
      slipped_minutes: 52,
    },
    blocks: [
      {
        id: "block-1",
        start_time: "09:00",
        end_time: "10:30",
        title: "Deep work: Planner polish",
        planned_minutes: 90,
        focused_minutes: 71,
        slipped_minutes: 19,
        opens: 7,
        top_distraction: "x.com",
      },
    ],
    top_distractions: [
      {
        label: "x.com",
        opens: 18,
        active_minutes: 37,
        context: "mostly during 09:00 block",
      },
    ],
    habits: [
      {
        id: "habit-1",
        title: "Phone away",
        done: true,
        source: "manual",
        evidence: null,
      },
    ],
  })),
  completeFocusHabit: vi.fn(async () => undefined),
  deleteFocusHabitCompletion: vi.fn(async () => undefined),
  createFocusHabit: vi.fn(async () => undefined),
  patchFocusHabit: vi.fn(async () => undefined),
  deleteFocusHabit: vi.fn(async () => undefined),
}));
vi.mock("../../api/focusCoach", () => ({
  getFocusCoach: vi.fn(async () => ({
    suggestions: [
      {
        kind: "time_of_day_quality",
        headline: "Your mornings are sharper",
        body: "Mean focus 4.5 in the morning vs 2.9 overall.",
        evidence: "focus_rating by time-of-day, last 2 weeks",
        composed: true,
      },
    ],
    trend: {
      days: [
        {
          day: "2026-06-27",
          focus_quality: 4.5,
          work_quality: 4.1,
          planned_min: 240,
          focused_min: 200,
          opens: 24,
          below_baseline: false,
        },
      ],
      follow_through: { done: 8, missed: 2, rate: 0.8 },
      top_ruptures: [{ label: "x.com", opens: 18 }],
      plan_vs_reality: {
        planned_min: 240,
        focused_min: 200,
        note: "52 minutes slipped from plan.",
      },
    },
    today: {
      sessions: [
        {
          block_id: "block-1",
          title: "Deep work: Planner polish",
          start: "09:00",
          end: "10:30",
          status: "done",
          feedback: { focus_rating: 4, work_rating: 4, note: "in the zone" },
        },
      ],
    },
  })),
}));
vi.mock("../../api/profile", () => ({
  getProfile: vi.fn(async () => ({
    user_id: "u1",
    sex_at_birth: "male",
    birth_year: 1990,
    height_cm: 178,
    primary_goal_id: null,
    weekly_cheat_meals_limit: 2,
    weekly_cheat_workouts_limit: 1,
    is_complete: true,
  })),
  putProfile: vi.fn(),
}));
import { getDashboard, getFitnessDays, getMeals, postCapture } from "../../api/fitness";
import { getProfile } from "../../api/profile";
import { Fitness } from "../../pages/Fitness";

function wrap(initial = "/fitness") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initial]}>
        <Fitness />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("Fitness page", () => {
  it("shows imported daily steps in the Physical dashboard", async () => {
    vi.mocked(getDashboard).mockResolvedValueOnce({
      date: "2026-05-11",
      weight: null,
      kcal: {
        consumed: 0,
        target: null,
        deficit_today: null,
        deficit_week_cum: 0,
        deficit_week_needed: null,
        protein_g: 0,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
      workout: null,
      cheat_budget: {
        meals_used: 0,
        meals_limit: 2,
        workouts_skipped_used: 0,
        workouts_skipped_limit: 1,
        week_start: "2026-05-11",
      },
      meals: [],
      workouts: [],
      activity: { steps: 7412, source_label: "Health Connect" },
    } as never);
    render(wrap());
    expect(
      await screen.findByText("7,412 steps · Health Connect"),
    ).toBeVisible();
  });

  it("renders the Fitness tab by default with stat row + capture box", async () => {
    render(wrap());
    expect(
      await screen.findByRole("heading", { name: "Physical" }),
    ).toBeInTheDocument();
    expect(
      screen.getByPlaceholderText(/log a meal, weight, workout/i),
    ).toBeInTheDocument();
    expect(await screen.findByText(/72.4 kg/)).toBeInTheDocument();
  });

  it("keeps the Fitness dashboard for the legacy issues query", async () => {
    vi.mocked(getProfile).mockResolvedValueOnce({
      user_id: "u1",
      sex_at_birth: "female",
      birth_year: 1990,
      height_cm: 178,
      primary_goal_id: null,
      weekly_cheat_meals_limit: 2,
      weekly_cheat_workouts_limit: 1,
      is_complete: false,
    });

    render(wrap("/fitness?tab=issues"));

    expect(
      await screen.findByRole("heading", { name: "Physical" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByPlaceholderText(/log a meal, weight, workout/i),
    ).toBeInTheDocument();
  });

  it("keeps the Fitness dashboard for the legacy period query", async () => {
    vi.mocked(getProfile).mockResolvedValueOnce({
      user_id: "u1",
      sex_at_birth: "female",
      birth_year: 1990,
      height_cm: 178,
      primary_goal_id: null,
      weekly_cheat_meals_limit: 2,
      weekly_cheat_workouts_limit: 1,
      is_complete: true,
    });
    render(wrap("/fitness?tab=period"));
    expect(
      await screen.findByPlaceholderText(/log a meal, weight, workout/i),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^period$/i }),
    ).not.toBeInTheDocument();
  });

  it.each(["male", "other", null] as const)(
    "keeps Fitness for %s profiles",
    async (sex_at_birth) => {
      vi.mocked(getProfile).mockResolvedValueOnce({
        user_id: "u1",
        sex_at_birth,
        birth_year: 1990,
        height_cm: 178,
        primary_goal_id: null,
        weekly_cheat_meals_limit: 2,
        weekly_cheat_workouts_limit: 1,
        is_complete: true,
      });
      render(wrap("/fitness?tab=period"));
      expect(
        await screen.findByPlaceholderText(/log a meal, weight, workout/i),
      ).toBeInTheDocument();
    },
  );

  it("renders the rich DayMealsList editor for the Workspace nutrition section", async () => {
    // Override the default `{ meals: [] }` mock for this case only — assert that
    // the full NutritionLogWithIngredients flows from /api/fitness/meals ->
    // useMealsByDate -> Fitness.tsx -> the rich DayMealsList editor.
    vi.mocked(getMeals).mockResolvedValueOnce({
      meals: [
        {
          id: "meal-1",
          date: "2026-05-20",
          meal_type: "dinner",
          meal_name: "paneer salad",
          consumed_at_time: null,
          total_kcal: 414.8,
          total_protein_g: null,
          total_carbs_g: null,
          total_fat_g: null,
          total_fiber_g: null,
          prepared_total_g: 501.5,
          consumed_g: 250,
          is_cheat_meal: false,
          is_skipped: false,
          ingredients: [
            {
              id: "ing-1",
              food_item_id: null,
              raw_text: "200g paneer",
              name: "paneer",
              qty: 200,
              unit: "g",
              grams_equivalent: 200,
              kcal: 207,
              protein_g: null,
              carbs_g: null,
              fat_g: null,
              fiber_g: null,
              confidence: "high",
              source: "seed",
            },
          ],
        },
      ],
    });

    render(wrap("/fitness?date=2026-05-20"));

    // The meal title proves the hook delivered data into the rich editor.
    const list = await screen.findByTestId("day-meals-list");
    expect(within(list).getByText("Dinner")).toBeInTheDocument();
    expect(await within(list).findByText(/paneer salad/i)).toBeInTheDocument();
    expect(within(list).getAllByText("414.8 kcal").length).toBeGreaterThan(0);

    // Expanding a meal exposes the inline Edit affordance (ingredient editor).
    fireEvent.click(
      await within(list).findByRole("button", { name: /paneer salad/i }),
    );
    expect(
      await within(list).findByRole("button", { name: "Edit" }),
    ).toBeInTheDocument();
  });

  it("uses the selected date for the physical day dashboard and capture submission", async () => {
    vi.mocked(getDashboard).mockImplementation(async (date) => ({
      date,
      weight: { weight_kg: 72.4, change_7d: -0.3, ma7_kg: 72.6 },
      kcal: {
        consumed: 1840,
        target: 2100,
        deficit_today: 260,
        deficit_week_cum: 1100,
        deficit_week_needed: 3500,
        protein_g: 90,
        carbs_g: 0,
        fat_g: 0,
        fiber_g: 0,
      },
      workout: { minutes_today: 0, calories_burned: 0, exercise_names: [] },
      cheat_budget: {
        meals_used: 0,
        meals_limit: 2,
        workouts_skipped_used: 0,
        workouts_skipped_limit: 1,
        week_start: "2026-05-19",
      },
      meals: [],
      workouts: [],
    }));
    vi.mocked(postCapture).mockResolvedValueOnce({
      input_source_id: "src-1",
      suggestions: [],
      saved: [{ table: "weight", id: "weight-1" }],
      resolution_issues: [],
    });

    render(wrap("/fitness?date=2026-05-20"));

    expect(await screen.findByTestId("day-meals-list")).toBeInTheDocument();
    expect(screen.getByTestId("date-2026-05-20")).toHaveAttribute(
      "aria-current",
      "date",
    );
    await waitFor(() =>
      expect(getDashboard).toHaveBeenCalledWith("2026-05-20"),
    );

    fireEvent.change(
      screen.getByPlaceholderText(/log a meal, weight, workout/i),
      {
        target: { value: "Lunch was paneer and rice" },
      },
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /capture/i }),
      ).not.toBeDisabled(),
    );
    await act(async () => {
      fireEvent.submit(
        screen.getByRole("button", { name: /capture/i }).closest("form")!,
      );
    });

    await waitFor(() => expect(postCapture).toHaveBeenCalledTimes(1));
    expect(vi.mocked(postCapture).mock.calls[0]?.[0]).toEqual({
      text: "Lunch was paneer and rice",
      source_type: "fitness_page",
      date: "2026-05-20",
    });
    expect(getDashboard).toHaveBeenCalledWith("2026-05-20");
    expect(
      screen.queryByRole("button", { name: /approve/i }),
    ).not.toBeInTheDocument();
  });

  it("composes the registered health View Components and the rich meals editor in the Workspace", async () => {
    render(wrap());

    expect(await screen.findByTestId("weight-trend-view")).toBeInTheDocument();
    expect(await screen.findByTestId("deficit-view")).toBeInTheDocument();
    expect(await screen.findByTestId("day-meals-list")).toBeInTheDocument();
  });

  it("moves the selected day from the week strip and keeps trends a separate band", async () => {
    render(wrap("/fitness?date=2026-05-20"));

    expect(
      await screen.findByTestId("fitness-trends-section"),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Pick meal date")).not.toBeInTheDocument();

    const dayButtons = screen
      .getAllByRole("button")
      .filter((b) => b.getAttribute("data-date"));
    const otherDay = dayButtons
      .map((b) => b.getAttribute("data-date"))
      .find((d) => d && d !== "2026-05-20");
    expect(otherDay).toBeTruthy();

    fireEvent.click(screen.getByTestId(`date-${otherDay}`));
    await waitFor(() => expect(getDashboard).toHaveBeenCalledWith(otherDay));
  });

  it("marks days returned by the days endpoint as having data", async () => {
    vi.mocked(getFitnessDays).mockResolvedValueOnce({
      days: ["2026-05-19", "2026-05-20"],
    });
    render(wrap("/fitness?date=2026-05-20"));

    await waitFor(() =>
      expect(screen.getByTestId("date-2026-05-19").className).toContain(
        "bg-accent-gold-pale",
      ),
    );
    expect(screen.getByTestId("date-2026-05-21").className).not.toContain(
      "bg-accent-gold-pale",
    );
  });

  it("keeps one natural-language capture box instead of separate logging inputs", async () => {
    render(wrap());

    expect(
      await screen.findByPlaceholderText(/log a meal, weight, workout/i),
    ).toBeVisible();
    expect(
      screen.queryByLabelText("Log today's weight (kg)"),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Log activity")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Log a meal")).not.toBeInTheDocument();
  });
});
