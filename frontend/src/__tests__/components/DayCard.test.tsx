import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DayCard } from "../../components/health/DayCard";
import type { HealthDay } from "../../types/healthPage";

const api = vi.hoisted(() => ({ getMeals: vi.fn(), getDashboard: vi.fn() }));
vi.mock("../../api/fitness", () => ({
  getMeals: api.getMeals,
  getDashboard: api.getDashboard,
}));

function day(extra: Partial<HealthDay> = {}): HealthDay {
  return {
    owner_id: "u1",
    date: "2026-12-09",
    today: "2026-12-14",
    week: [],
    kinds: ["weight", "food", "sleep", "activity"],
    kcal: null,
    protein_g: null,
    sleep_minutes: null,
    steps: null,
    weight_kg: null,
    episodes: [],
    cycle_line: null,
    ...extra,
  };
}

function renderCard(d: HealthDay) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <DayCard day={d} />
    </QueryClientProvider>,
  );
}

describe("DayCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getMeals.mockResolvedValue({ meals: [] });
    api.getDashboard.mockResolvedValue({ workouts: [] });
  });

  it("says Nothing logged when the day has nothing at all (AC5)", async () => {
    renderCard(day());
    expect(
      await screen.findByText("Nothing logged on Wed 9 Dec."),
    ).toBeVisible();
  });

  it("names one muted line per everyday kind with nothing (AC5)", async () => {
    renderCard(day({ weight_kg: 72.4 }));
    expect(await screen.findByText("No meals")).toBeVisible();
    expect(screen.getByText("No sleep")).toBeVisible();
    expect(screen.getByText("No steps or workouts")).toBeVisible();
    expect(screen.queryByText("No weigh-in")).not.toBeInTheDocument();
    expect(screen.queryByText(/Nothing logged/)).not.toBeInTheDocument();
  });

  it("lists steps, cycle line and episodes inline (AC1)", async () => {
    renderCard(
      day({
        steps: 8420,
        cycle_line: "Period · day 2",
        episodes: [
          {
            issue_id: "k",
            title: "Knee ache",
            severity: 4,
            card_key: "condition:k",
          },
        ],
      }),
    );
    expect(await screen.findByText("8,420 steps")).toBeVisible();
    expect(screen.getByText("Period · day 2")).toBeVisible();
    expect(screen.getByText("Knee ache · severity 4")).toBeVisible();
  });

  it("puts each row on its own line, an episode and the muted lines included", async () => {
    renderCard(
      day({
        steps: 8420,
        sleep_minutes: 420,
        episodes: [
          {
            issue_id: "k",
            title: "Knee ache",
            severity: 6,
            card_key: "condition:k",
          },
          {
            issue_id: "k",
            title: "Knee ache",
            severity: 3,
            card_key: "condition:k",
          },
        ],
      }),
    );
    // The muted lines appear once the day's meal and workout reads settle.
    await screen.findByText("No weigh-in");
    const rows = [
      screen.getByText("8,420 steps"),
      screen.getByText("Knee ache · severity 6"),
      screen.getByText("Knee ache · severity 3"),
      screen.getByText("No weigh-in"),
      screen.getByText("No meals"),
    ];
    for (const row of rows) expect(row.tagName).toBe("P");
  });

  it("shows a shared viewer only episodes and cycle, with no everyday lines and no own-record reads (AC11)", async () => {
    renderCard(
      day({
        kinds: [],
        cycle_line: "Period · day 2",
      }),
    );
    expect(await screen.findByText("Period · day 2")).toBeVisible();
    expect(screen.queryByText(/^No /)).not.toBeInTheDocument();
    expect(api.getMeals).not.toHaveBeenCalled();
    expect(api.getDashboard).not.toHaveBeenCalled();
  });
});
