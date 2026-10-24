import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { PlannerRail } from "../../components/PlannerRail";
import type {
  GuidelineProgress,
  PlannerDigitalWellbeing,
} from "../../types/planner";

const digitalWellbeing: PlannerDigitalWellbeing = {
  segments: [],
  focus_block_compliance: [],
  focus_summary: {
    required_focus_minutes: 240,
    today_focus_minutes: 90,
    in_block_distraction_minutes: 0,
    blocks: [],
  },
};

function guideline(
  overrides: Partial<GuidelineProgress> = {},
): GuidelineProgress {
  return {
    guideline_id: "work-hours",
    kind: "generic",
    is_hard: false,
    dow_applies_today: true,
    generic: { text: "Protect two hours of deep work" },
    rule_violations: [],
    ...overrides,
  };
}

describe("PlannerRail", () => {
  it("keeps the digital wellbeing and guidelines context", () => {
    render(
      <MemoryRouter>
        <PlannerRail
          guidelines={[guideline()]}
          digitalWellbeing={digitalWellbeing}
        />
      </MemoryRouter>,
    );

    expect(screen.getByText("Focus today")).toBeInTheDocument();
    expect(
      screen.getByText(/Protect two hours of deep work/),
    ).toBeInTheDocument();
    expect(screen.getByText("Guidelines")).toBeInTheDocument();
  });

  it("has no plan-my-day, reasoning or tradeoff affordances", () => {
    render(
      <MemoryRouter>
        <PlannerRail
          guidelines={[guideline()]}
          digitalWellbeing={digitalWellbeing}
        />
      </MemoryRouter>,
    );

    expect(screen.queryByRole("button", { name: /plan my day/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /replan/i })).toBeNull();
    expect(screen.queryByText(/day strategy/i)).toBeNull();
    expect(screen.queryByText(/schedule reasoning/i)).toBeNull();
    expect(screen.queryByText(/jarvis needs your call/i)).toBeNull();
    expect(screen.queryByText(/not scheduled/i)).toBeNull();
  });
});
