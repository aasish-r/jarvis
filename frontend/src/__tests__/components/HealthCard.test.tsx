import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { HealthCard } from "../../components/health/HealthCard";
import { addDays, todayLocalIso } from "../../lib/dates";
import type { AxiosAdapter } from "axios";
import api from "../../api/client";
import { getDashboard, getMeals } from "../../api/fitness";
import type { HealthCardChart, HealthCardData } from "../../types/healthPage";

vi.mock("../../api/fitness", () => ({
  getMeals: vi.fn(),
  getDashboard: vi.fn(),
  postNutritionSkip: vi.fn(),
  deleteNutritionLog: vi.fn(),
  patchNutritionLog: vi.fn(),
  patchFitnessLog: vi.fn(),
  deleteFitnessLog: vi.fn(),
  patchMeal: vi.fn(),
}));

function wrap(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

function chart(over: Partial<HealthCardChart> = {}): HealthCardChart {
  return {
    form: "line",
    range_label: "30 days",
    points: [
      { x: "2026-11-01", y: 80, row: null, col: null, highlight: false },
      { x: "2026-11-02", y: 79, row: null, col: null, highlight: true },
    ],
    target: null,
    unit: "kg",
    ...over,
  };
}

function card(over: Partial<HealthCardData> = {}): HealthCardData {
  return {
    key: "weight",
    kind: "weight",
    title: "Weight",
    value: "79 kg",
    sentence: "Down 1 kg this month.",
    chart: chart(),
    footer: [{ text: "Last weigh-in 2026-11-02", link: null }],
    empty_line: null,
    chip: "Body",
    pinned: false,
    needs_attention: false,
    last_activity: null,
    goal: null,
    ...over,
  };
}

const workout = (id: string, source_kind: string | null) => ({
  id,
  log_type: "workout",
  exercise_name: source_kind ? "Run" : "Squats",
  duration_minutes: 30,
  calories_burned: 200,
  calorie_source: null,
  started_at: null,
  notes: null,
  source_kind,
  source_label: source_kind ? "Health Connect" : null,
});

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getMeals).mockResolvedValue({ meals: [] } as never);
  vi.mocked(getDashboard).mockResolvedValue({
    workouts: [workout("w1", null), workout("w2", "health_connect")],
  } as never);
});

describe("HealthCard", () => {
  it("shows title, value, sentence, one chart with its range, and a joined footer", () => {
    render(
      wrap(
        <HealthCard
          card={card({
            footer: [
              { text: "Last weigh-in 2026-11-02", link: null },
              { text: "Target 70 kg", link: null },
            ],
          })}
        />,
      ),
    );
    expect(screen.getByText("Weight")).toBeInTheDocument();
    expect(screen.getByText("79 kg")).toBeInTheDocument();
    expect(screen.getByText("Down 1 kg this month.")).toBeInTheDocument();
    expect(screen.getAllByRole("img")).toHaveLength(1);
    expect(screen.getByText("30 days")).toBeInTheDocument();
    expect(
      screen.getByText("Target 70 kg").parentElement?.parentElement,
    ).toHaveTextContent("Last weigh-in 2026-11-02 · Target 70 kg");
  });

  it("draws a dashed target line when the chart has a target", () => {
    const { rerender } = render(wrap(<HealthCard card={card()} />));
    expect(screen.queryByTestId("chart-target")).not.toBeInTheDocument();
    rerender(
      wrap(<HealthCard card={card({ chart: chart({ target: 70 }) })} />),
    );
    expect(screen.getByTestId("chart-target")).toHaveAttribute(
      "stroke-dasharray",
    );
  });

  it.each([
    ["bars", 14],
    ["weekly_bars", 13],
    ["cycle_lengths", 6],
  ] as const)("draws %s as one bar per point", (form, n) => {
    const points = Array.from({ length: n }, (_, i) => ({
      x: `p${i}`,
      y: 20 + i,
      row: null,
      col: null,
      highlight: false,
    }));
    const { container } = render(
      wrap(
        <HealthCard
          card={card({ chart: chart({ form, points, target: 25 }) })}
        />,
      ),
    );
    expect(container.querySelectorAll("svg rect")).toHaveLength(n);
  });

  it("draws the 12x7 heatmap as 84 cells", () => {
    const points = Array.from({ length: 84 }, (_, i) => ({
      x: `d${i}`,
      y: i % 3,
      row: i % 7,
      col: Math.floor(i / 7),
      highlight: false,
    }));
    render(
      wrap(
        <HealthCard
          card={card({ chart: chart({ form: "heatmap", points }) })}
        />,
      ),
    );
    expect(screen.getAllByTestId("heat-cell")).toHaveLength(84);
  });

  it("renders a Cycle card with its cycle-length bars", () => {
    render(
      wrap(
        <HealthCard
          card={card({
            key: "cycle",
            kind: "cycle",
            title: "Cycle",
            value: "Day 12",
            sentence: "Next period likely around Dec 14.",
            chart: chart({
              form: "cycle_lengths",
              range_label: "6 cycles",
              points: [28, 29, 27, 28, 30, 28].map((y, i) => ({
                x: `c${i}`,
                y,
                row: null,
                col: null,
                highlight: false,
              })),
            }),
          })}
        />,
      ),
    );
    expect(screen.getByText("Day 12")).toBeInTheDocument();
    expect(screen.getByText("6 cycles")).toBeInTheDocument();
  });

  it("says what to tell Jarvis when nothing is logged today", () => {
    render(
      wrap(
        <HealthCard
          card={card({
            empty_line: "Nothing logged today. Tell Jarvis what you ate.",
          })}
        />,
      ),
    );
    expect(
      screen.getByText("Nothing logged today. Tell Jarvis what you ate."),
    ).toBeInTheDocument();
  });

  it("shows goal progress, pace and this week's habits in the footer", () => {
    render(
      wrap(
        <HealthCard
          card={card({
            goal: {
              id: "g1",
              name: "Get to 70 kg by March",
              progress: "1.7 of 4.1 kg lost",
              pace: "behind",
              habits: [{ title: "Walk 8k steps", done: 3, planned: 5 }],
            },
          })}
        />,
      ),
    );
    expect(screen.getByTestId("goal-footer")).toHaveTextContent(
      "1.7 of 4.1 kg lost · Behind pace · Walk 8k steps 3/5 this week",
    );
  });

  it("opens a visit brief from the footer", () => {
    const onFooterLink = vi.fn();
    render(
      wrap(
        <HealthCard
          card={card({
            footer: [{ text: "Visit brief ready", link: "visit_brief:c1" }],
          })}
          onFooterLink={onFooterLink}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Visit brief ready" }));
    expect(onFooterLink).toHaveBeenCalledWith("visit_brief:c1");
  });

  it("offers Archive on every card and no Move to top", () => {
    const onArchive = vi.fn();
    render(wrap(<HealthCard card={card()} onArchive={onArchive} />));
    fireEvent.click(screen.getByRole("button", { name: "Weight options" }));
    expect(
      screen.queryByRole("menuitem", { name: /top|pin/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("menuitem", { name: "Done" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("menuitem", { name: "Delete" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
    expect(onArchive).toHaveBeenCalledTimes(1);
  });

  it("offers Done, Archive and Delete on a condition card", () => {
    const onArchive = vi.fn();
    const onDone = vi.fn();
    const onDelete = vi.fn();
    render(
      wrap(
        <HealthCard
          card={card({
            key: "condition:back",
            kind: "condition",
            title: "Back pain",
            chart: null,
          })}
          onArchive={onArchive}
          onDone={onDone}
          onDelete={onDelete}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Back pain options" }));
    expect(
      screen.getAllByRole("menuitem").map((item) => item.textContent),
    ).toEqual(["Done", "Archive", "Delete"]);
    fireEvent.click(screen.getByRole("menuitem", { name: "Done" }));
    expect(onDone).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Back pain options" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it("offers no ⋯ menu to a read-only viewer", () => {
    render(wrap(<HealthCard card={card()} />));
    expect(
      screen.queryByRole("button", { name: "Weight options" }),
    ).not.toBeInTheDocument();
  });

  it("Food's Day ▾ lists meals with edit controls and steps back a day", async () => {
    const today = todayLocalIso();
    vi.mocked(getMeals).mockResolvedValue({
      meals: [
        {
          id: "m1",
          date: today,
          meal_type: "lunch",
          meal_name: "dal",
          consumed_at_time: null,
          total_kcal: 300,
          is_cheat_meal: false,
          is_skipped: false,
          ingredients: [],
        },
      ],
    } as never);
    render(
      wrap(
        <HealthCard
          card={card({
            key: "food",
            kind: "food",
            title: "Food",
            footer: [{ text: "Protein 80 g", link: "day_meals" }],
          })}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Day ▾" }));
    fireEvent.click(await screen.findByRole("button", { name: /dal/ }));
    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Earlier day" }));
    await waitFor(() =>
      expect(getMeals).toHaveBeenCalledWith(addDays(today, -1)),
    );
    expect(await screen.findByText(/Meals · Yesterday/)).toBeInTheDocument();
  });

  it("Steps & workouts' Day ▾ keeps Health Connect rows read-only", async () => {
    render(
      wrap(
        <HealthCard
          card={card({
            key: "activity",
            kind: "activity",
            title: "Steps & workouts",
            footer: [{ text: "2 workouts this week", link: "day_workouts" }],
          })}
        />,
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Day ▾" }));
    await screen.findByText("Squats");
    expect(screen.getByText("Run")).toBeInTheDocument();
    // One editable workout (Edit + Delete), the imported one has neither.
    expect(screen.getAllByRole("button", { name: "Edit" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Delete" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Earlier day" }));
    await waitFor(() =>
      expect(getDashboard).toHaveBeenCalledWith(addDays(todayLocalIso(), -1)),
    );
  });

  it("opens Episodes ▾ in place for a condition card and closes it again", async () => {
    const detail = {
      id: "back",
      domain: "physical",
      display_name: "Lower-back pain",
      normalized_name: "lower-back pain",
      primary_category: "Pain",
      merged_into_id: null,
      created_at: "",
      updated_at: "",
      first_reported_date: null,
      latest_reported_date: null,
      reported_day_count: 0,
      observed_runs: [],
      period_overlap: null,
      occurrences: [],
    };
    const adapter: AxiosAdapter = async (config) => ({
      data: detail,
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    });
    const original = api.defaults.adapter;
    api.defaults.adapter = adapter;
    const onFooterLink = vi.fn();
    try {
      render(
        wrap(
          <HealthCard
            onFooterLink={onFooterLink}
            card={card({
              key: "condition:back",
              kind: "condition",
              title: "Lower-back pain",
              footer: [
                { text: "Last episode Dec 2", link: null },
                { text: "Episodes ▾", link: "episodes:back" },
              ],
            })}
          />,
        ),
      );
      const toggle = screen.getByRole("button", { name: "Episodes ▾" });
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      fireEvent.click(toggle);
      expect(
        await screen.findByRole("region", {
          name: "Lower-back pain episodes",
        }),
      ).toBeInTheDocument();
      expect(toggle).toHaveAttribute("aria-expanded", "true");
      expect(onFooterLink).not.toHaveBeenCalled();
      fireEvent.click(toggle);
      expect(
        screen.queryByRole("region", { name: "Lower-back pain episodes" }),
      ).not.toBeInTheDocument();
    } finally {
      api.defaults.adapter = original;
    }
  });
});
