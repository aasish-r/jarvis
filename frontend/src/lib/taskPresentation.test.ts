import { describe, expect, it } from "vitest";
import { isOverdue, taskBadges, taskBorder } from "./taskPresentation";

const TODAY = "2026-09-20";

describe("isOverdue", () => {
  it("is true for a scheduled date before today", () => {
    expect(isOverdue({ scheduled_date: "2026-09-19" }, { today: TODAY })).toBe(
      true,
    );
  });

  it("is false for today and future dates", () => {
    expect(isOverdue({ scheduled_date: TODAY }, { today: TODAY })).toBe(false);
    expect(isOverdue({ scheduled_date: "2026-09-21" }, { today: TODAY })).toBe(
      false,
    );
  });

  it("is false when there is no scheduled date", () => {
    expect(isOverdue({ scheduled_date: null }, { today: TODAY })).toBe(false);
  });

  it("only marks the scheduled column overdue", () => {
    expect(
      isOverdue(
        { scheduled_date: "2026-09-19" },
        { today: TODAY, column: "scheduled" },
      ),
    ).toBe(true);
    expect(
      isOverdue(
        { scheduled_date: "2026-09-19" },
        { today: TODAY, column: "confirmed" },
      ),
    ).toBe(false);
  });
});

describe("taskBorder", () => {
  it("is empty for an ordinary task", () => {
    expect(taskBorder({ priority: 3 })).toBe("");
  });

  it("gives a high-priority task a red edge at both weights", () => {
    expect(taskBorder({ priority: 2 })).toBe(
      "border-l-[3px] border-l-accent-red",
    );
    expect(taskBorder({ priority: 2 }, { weight: "thin" })).toBe(
      "border-l-2 border-l-accent-red",
    );
  });

  it("gives an overdue task a red edge", () => {
    expect(taskBorder({ priority: 3 }, { overdue: true })).toBe(
      "border-l-[3px] border-l-accent-red",
    );
    expect(taskBorder({ priority: 3 }, { weight: "thin", overdue: true })).toBe(
      "border-l-2 border-l-accent-red",
    );
  });

  it("gives an AI-suggested task a gold edge", () => {
    expect(taskBorder({ priority: 3, ai_reasoning: "because" })).toBe(
      "border-l-[3px] border-l-accent-gold bg-bg-edit",
    );
    expect(
      taskBorder({ priority: 3, ai_reasoning: "because" }, { weight: "thin" }),
    ).toBe("border-l-2 border-l-accent-gold");
  });

  it("prefers the priority edge over the AI edge", () => {
    expect(taskBorder({ priority: 1, ai_reasoning: "because" })).toBe(
      "border-l-[3px] border-l-accent-red",
    );
  });

  it("treats null AI reasoning as ordinary", () => {
    expect(taskBorder({ priority: 3, ai_reasoning: null })).toBe("");
  });
});

describe("taskBadges", () => {
  it("shows the priority badge only at the extremes by default", () => {
    expect(taskBadges({ priority: 3 })).toEqual([]);
    expect(taskBadges({ priority: 2 })).toEqual([
      { id: "priority", label: "P2", variant: "danger" },
    ]);
    expect(taskBadges({ priority: 4 })).toEqual([
      { id: "priority", label: "P4", variant: "danger" },
    ]);
  });

  it("shows the priority badge at any priority on the board", () => {
    expect(taskBadges({ priority: 3 }, { priority: "always" })).toEqual([
      { id: "priority", label: "P3", variant: "neutral" },
    ]);
  });

  it("includes goal, effort, estimate, comments and status when present", () => {
    expect(
      taskBadges({
        priority: 3,
        goal_id: "goal-1",
        effort_level: "high",
        effort_category: "focus",
        estimated_minutes: 30,
        comment_count: 2,
        status: "in_progress",
      }),
    ).toEqual([
      { id: "goal", label: "↳ goal", variant: "gold" },
      { id: "effort", label: "high · focus", variant: "neutral" },
      { id: "estimate", label: "~30m", variant: "neutral" },
      {
        id: "comments",
        label: "💬 2",
        variant: "plain",
        ariaLabel: "2 comments",
      },
      { id: "status", label: "In progress", variant: "neutral" },
    ]);
  });

  it("omits a badge when its field is absent or empty", () => {
    expect(taskBadges({ priority: 3, effort_level: "high" })).toEqual([]);
    expect(taskBadges({ priority: 3, comment_count: 0 })).toEqual([]);
    expect(taskBadges({ priority: 3, estimated_minutes: null })).toEqual([]);
  });

  it("filters to the requested badges", () => {
    expect(
      taskBadges(
        { priority: 1, goal_id: "goal-1", status: "confirmed" },
        { include: ["goal", "status"] },
      ),
    ).toEqual([
      { id: "goal", label: "↳ goal", variant: "gold" },
      { id: "status", label: "Confirmed", variant: "neutral" },
    ]);
  });
});
