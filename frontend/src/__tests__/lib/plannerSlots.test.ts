import { describe, expect, it } from "vitest";
import {
  addMinutesToTime,
  buildDateTime,
  compareTimes,
  deriveTaskSlotTitle,
  durationMinutes,
  normalizeSlotTitle,
} from "../../lib/plannerSlots";
import type { PlannerTaskSummary } from "../../types/api";

function makeTask(
  overrides: Partial<PlannerTaskSummary> = {},
): PlannerTaskSummary {
  return {
    id: "task-1",
    title: "Write launch notes",
    priority: 2,
    effort_category: null,
    goal_id: null,
    due_date: null,
    estimated_minutes: 45,
    completed_at: null,
    ...overrides,
  };
}

describe("plannerSlots helpers", () => {
  it("adds minutes to HH:MM values with 24-hour wrapping", () => {
    expect(addMinutesToTime("09:30", 45)).toBe("10:15");
    expect(addMinutesToTime("23:30", 60)).toBe("00:30");
  });

  it("builds local datetime strings without timezone conversion", () => {
    expect(buildDateTime("2026-05-28", "09:30")).toBe("2026-05-28T09:30:00");
  });

  it("compares and measures time ranges", () => {
    expect(compareTimes("09:00", "09:30")).toBeLessThan(0);
    expect(durationMinutes("09:15", "10:45")).toBe(90);
  });

  it("normalizes slot titles for form validation", () => {
    expect(normalizeSlotTitle("  Morning focus  ")).toBe("Morning focus");
    expect(normalizeSlotTitle("   ")).toBeNull();
  });

  it("derives task slot titles from effort category before task text", () => {
    expect(
      deriveTaskSlotTitle(
        makeTask({ title: "File taxes", effort_category: "admin" }),
      ),
    ).toBe("Admin Block");
    expect(deriveTaskSlotTitle(makeTask({ title: "File taxes" }))).toBe(
      "File taxes",
    );
  });
});
