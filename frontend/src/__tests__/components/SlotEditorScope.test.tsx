import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SlotEditor } from "../../components/SlotEditor";
import type { RecurrenceInput, TimeBlockOut } from "../../types/planner";

const weekly: RecurrenceInput = {
  freq: "weekly",
  interval: 1,
  weekdays: [0, 2, 4],
  month_day: null,
  until: null,
  count: null,
};

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "slot-1",
    title: "Morning writing",
    starts_at: "2026-09-21T09:00:00",
    ends_at: "2026-09-21T10:00:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "personal",
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

describe("SlotEditor recurrence scope flow", () => {
  it("asks which slots before saving a series occurrence", async () => {
    const onUpdate = vi.fn();
    render(
      <SlotEditor
        block={makeBlock({ series_id: "series-1", recurrence: weekly })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.getByTestId("scope-option-this")).toBeInTheDocument();
    expect(onUpdate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("scope-option-all"));

    await waitFor(() =>
      expect(onUpdate).toHaveBeenCalledWith(
        "slot-1",
        expect.objectContaining({ scope: "all", recurrence: weekly }),
      ),
    );
  });

  it("does not ask for a standalone slot", () => {
    const onUpdate = vi.fn();
    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.queryByTestId("scope-option-this")).not.toBeInTheDocument();
    expect(onUpdate).toHaveBeenCalledTimes(1);
    expect(onUpdate.mock.calls[0][1]).not.toHaveProperty("scope");
  });

  it("deletes through the parent without asking (the page owns that question)", () => {
    const onDelete = vi.fn();
    render(
      <SlotEditor
        block={makeBlock({ series_id: "series-1", recurrence: weekly })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onDelete={onDelete}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Delete slot" }));

    expect(onDelete).toHaveBeenCalledWith("slot-1");
  });
});
