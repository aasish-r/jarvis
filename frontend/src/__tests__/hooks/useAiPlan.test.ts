import { describe, expect, it } from "vitest";
import { blockToSlotRequest } from "../../hooks/useAiPlan";

describe("blockToSlotRequest", () => {
  it("carries life_area into the create request", () => {
    expect(
      blockToSlotRequest(
        {
          starts_at: "09:00",
          ends_at: "09:30",
          block_type: "task",
          effort_category: "deep_work",
          life_area: "work",
          task_ids: ["task-1"],
          reasoning: "Keep the work block together.",
          is_existing_move: false,
        },
        "2026-05-28",
      ),
    ).toMatchObject({
      block_type: "task",
      source: "ai",
      starts_at: "2026-05-28T09:00:00",
      ends_at: "2026-05-28T09:30:00",
      life_area: "work",
      task_ids: ["task-1"],
    });
  });

  it("defaults missing life_area to personal", () => {
    expect(
      blockToSlotRequest(
        {
          starts_at: "11:30",
          ends_at: "12:00",
          block_type: "task",
          effort_category: null,
          task_ids: [],
          reasoning: "Fallback block.",
          is_existing_move: false,
        },
        "2026-05-28",
      ),
    ).toMatchObject({
      life_area: "personal",
    });
  });
});
