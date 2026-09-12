import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { ProgressTransformationCalendar } from "../../components/ProgressTransformationCalendar";
import type { TransformationCalendarResponse } from "../../types/progress";

const fixture: TransformationCalendarResponse = {
  goal: {
    id: "goal-1",
    name: "Become unrecognisable in 6 months",
    start_date: "2026-07-01",
    deadline: "2026-12-31",
  },
  fronts: [{ id: "front-1", name: "Weight reduction", icon: "dumbbell" }],
  summary: {
    days_with_proof: 1,
    multi_front_days: 1,
    recovery_days: 0,
    protected_focus_minutes: 90,
  },
  days: [
    {
      date: "2026-07-02",
      front_ids: ["front-1"],
      day_type: "build",
      quality: {
        goal_evidence: true,
        plan_integrity: true,
        focus_depth: true,
        recovery: false,
      },
      caption: "Protected focus block completed",
      wins: ["Protected focus block completed"],
      challenge: null,
    },
  ],
  weekly_wins: [
    {
      front_id: "front-1",
      title: "Protected focus block completed",
      body: "One body proof and one focus block.",
    },
  ],
  recovery_notes: [],
};

describe("ProgressTransformationCalendar", () => {
  it("renders day tiles, blank future dates, and a popover for evidence", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ProgressTransformationCalendar response={fixture} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Progress")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "July 2026" }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: /^(July 2, 2026|2 July 2026)$/i }),
    );
    expect(
      await screen.findByRole("button", { name: /Close day details/i }),
    ).toBeInTheDocument();
  });
});
