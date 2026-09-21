import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WeeklyReflection } from "../../components/WeeklyReflection";

describe("WeeklyReflection", () => {
  it("renders the stored weekly detail", () => {
    render(
      <WeeklyReflection
        reflection={{
          id: "weekly-1",
          week_start: "2026-07-27",
          narrative: "A steadier week than it felt.",
          patterns: [{ observation: "Morning focus held best." }],
          wins: ["Shipped the planner"],
          promises: [{ text: "Start the mock test tomorrow", source_date: "2026-07-30" }],
          reflection_question: "What will you protect next week?",
          push_level_used: 2,
          generated_at: "2026-08-02T16:30:00Z",
          wellbeing_week: {
            active_minutes: 80,
            by_category: [{ category: "social", active_seconds: 3000, opens: 4 }],
            top_distractions: [{ domain: "reddit.com", minutes: 50 }],
          },
        }}
      />,
    );

    expect(screen.getByText("Your week")).toBeInTheDocument();
    expect(screen.getByText("A steadier week than it felt.")).toBeInTheDocument();
    expect(screen.getByText("Morning focus held best.")).toBeInTheDocument();
    expect(screen.getByText("Done that week")).toBeInTheDocument();
    expect(screen.getByText("Shipped the planner")).toBeInTheDocument();
    expect(screen.getByText("Planned next, not yet done")).toBeInTheDocument();
    expect(screen.getByText("Start the mock test tomorrow")).toBeInTheDocument();
    expect(screen.getByText("social")).toBeInTheDocument();
    expect(screen.getByText("reddit.com")).toBeInTheDocument();
    expect(screen.getByText("What will you protect next week?")).toBeInTheDocument();
  });
});
