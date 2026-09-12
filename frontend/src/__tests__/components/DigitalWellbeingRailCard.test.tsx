import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DigitalWellbeingRailCard } from "../../components/DigitalWellbeingRailCard";
import type { PlannerDigitalWellbeing } from "../../types/planner";

const fixture: PlannerDigitalWellbeing = {
  segments: [],
  focus_summary: {
    required_focus_minutes: 240,
    today_focus_minutes: 90,
    in_block_distraction_minutes: 18,
    in_block_distraction_opens: 2,
    blocks: [],
  },
  focus_block_compliance: [
    {
      id: "focus-1",
      title: "Write",
      status: "distracted",
      distraction_minutes: 18,
    },
  ],
};

describe("DigitalWellbeingRailCard", () => {
  it("shows focus metrics without day-wide or source detail", () => {
    render(<DigitalWellbeingRailCard digitalWellbeing={fixture} />);

    expect(screen.getByText("Required focus")).toBeVisible();
    expect(screen.getByText("Today focus")).toBeVisible();
    expect(screen.getByText("Distracted in focus")).toBeVisible();
    expect(screen.getByText("18m")).toBeVisible();
    expect(screen.getByText("2 distractions")).toBeVisible();
    expect(screen.queryByText("Write")).not.toBeInTheDocument();
    expect(screen.queryByText(/YouTube|day-wide/i)).not.toBeInTheDocument();
  });
});
