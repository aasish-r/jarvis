import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { FocusCoachDashboard } from "../../components/FocusCoachDashboard";
import type { FocusCoachResponse } from "../../types/api";

vi.mock("../../api/focusCoach", () => ({
  getFocusCoach: vi.fn(),
}));

import { getFocusCoach } from "../../api/focusCoach";

function withClient(node: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={queryClient}>{node}</QueryClientProvider>;
}

const full: FocusCoachResponse = {
  suggestions: [
    {
      kind: "time_of_day_quality",
      headline: "Your mornings are sharper",
      body: "Mean focus 4.5 in the morning vs 2.9 overall. Protect deep work here.",
      evidence: "focus_rating by time-of-day, last 2 weeks",
      composed: true,
    },
  ],
  trend: {
    days: [
      {
        day: "2026-06-20",
        focus_quality: 4.5,
        work_quality: 4,
        planned_min: 120,
        focused_min: 110,
        opens: 3,
        below_baseline: false,
      },
      {
        day: "2026-06-21",
        focus_quality: 2,
        work_quality: 3,
        planned_min: 120,
        focused_min: 40,
        opens: 12,
        below_baseline: true,
      },
    ],
    follow_through: { done: 8, missed: 2, rate: 0.8 },
    top_ruptures: [{ label: "youtube.com", opens: 34 }],
    plan_vs_reality: {
      planned_min: 240,
      focused_min: 150,
      note: "below your baseline",
    },
  },
  today: {
    sessions: [
      {
        block_id: "b1",
        title: "Deep work",
        start: "09:00",
        end: "10:00",
        status: "done",
        feedback: { focus_rating: 4, work_rating: 4, note: "in the zone" },
      },
    ],
  },
};

beforeEach(() => vi.clearAllMocks());

describe("FocusCoachDashboard", () => {
  it("renders the suggestion headline and its evidence citation", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    expect(await screen.findByText("Your mornings are sharper")).toBeTruthy();
    expect(screen.getByText(/focus_rating by time-of-day/)).toBeTruthy();
  });

  it("marks below-baseline trend days distinctly", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    const bad = await screen.findByTestId("trend-day-2026-06-21");
    expect(bad.className).toContain("below-baseline");
  });

  it("renders the follow-through rate", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    expect(await screen.findByText(/8 done/)).toBeTruthy();
    expect(screen.getByText(/80%/)).toBeTruthy();
  });

  it("expands the today drill-in to show session status and feedback", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue(full);
    render(withClient(<FocusCoachDashboard />));
    expect(screen.queryByText("in the zone")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /today/i }));
    expect(await screen.findByText("in the zone")).toBeTruthy();
  });

  it("renders an empty suggestions layer without fabricating", async () => {
    vi.mocked(getFocusCoach).mockResolvedValue({ ...full, suggestions: [] });
    render(withClient(<FocusCoachDashboard />));
    expect(await screen.findByText(/no suggestions yet/i)).toBeTruthy();
  });
});
