import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SlotEditor } from "../../components/SlotEditor";
import type { RecurrenceInput, TimeBlockOut } from "../../types/planner";

const { createDispositionMock } = vi.hoisted(() => ({
  createDispositionMock: vi.fn(),
}));

vi.mock("../../api/coaching", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/coaching")>();
  return { ...actual, createDisposition: createDispositionMock };
});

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

function renderEditor(block: TimeBlockOut) {
  const onUpdate = vi.fn();
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <SlotEditor
        block={block}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={onUpdate}
        onClose={vi.fn()}
      />
    </QueryClientProvider>,
  );
  return { ...view, onUpdate };
}

describe("SlotEditor recurrence scope flow", () => {
  it("asks which slots before saving a series occurrence", async () => {
    const { onUpdate } = renderEditor(
      makeBlock({ series_id: "series-1", recurrence: weekly }),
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
    const { onUpdate } = renderEditor(makeBlock());

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.queryByTestId("scope-option-this")).not.toBeInTheDocument();
    expect(onUpdate).toHaveBeenCalledTimes(1);
    expect(onUpdate.mock.calls[0][1]).not.toHaveProperty("scope");
  });

  it("offers the recurrence scope in the cancel popover, defaulting to this slot", async () => {
    createDispositionMock.mockResolvedValue({
      item: {
        ref_type: "time_block",
        ref_id: "slot-1",
        title: "Morning writing",
        status: "cancelled",
        minutes: 60,
        disposition: null,
      },
      next_step: "",
      day_line: null,
    });
    renderEditor(makeBlock({ series_id: "series-1", recurrence: weekly }));

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));

    expect(screen.getByTestId("cancel-scope-this")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByTestId("cancel-scope-following"));
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({
          outcome: "dropped",
          scope: "following",
          day: "2026-09-21",
        }),
      ),
    );
  });

  it("hides the scope choice for a standalone slot", () => {
    renderEditor(makeBlock());

    fireEvent.click(screen.getByRole("button", { name: "Cancel slot" }));

    expect(screen.queryByTestId("cancel-scope-this")).not.toBeInTheDocument();
  });
});
