import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GridBlock } from "../../components/GridBlock";
import type { RecurrenceInput, TimeBlockOut } from "../../types/planner";

vi.mock("@dnd-kit/core", () => ({
  useDraggable: () => ({
    attributes: {},
    listeners: {},
    setNodeRef: vi.fn(),
    transform: null,
    isDragging: false,
  }),
}));

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation(() => ({
    matches: false,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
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
    id: "b1",
    title: "Morning writing",
    starts_at: "2026-09-21T07:00:00",
    ends_at: "2026-09-21T07:30:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "personal",
    effort_category: null,
    notes: null,
    goal: null,
    tasks: [],
    ...overrides,
  };
}

describe("GridBlock recurrence", () => {
  it("renders the cadence chip when the slot repeats", () => {
    render(
      <GridBlock
        block={makeBlock({ recurrence: weekly, series_id: "series-1" })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(screen.getByTestId("repeat-chip")).toHaveTextContent(
      "↻ Mon, Wed, Fri",
    );
  });

  it("omits the chip for a one-off slot", () => {
    render(<GridBlock block={makeBlock()} type="task" gridStartHour={8} />);

    expect(screen.queryByTestId("repeat-chip")).not.toBeInTheDocument();
  });

  it("renders an occurrence's attached tasks as chips, keeping the repeat chip", () => {
    render(
      <GridBlock
        block={makeBlock({
          starts_at: "2026-09-21T07:00:00",
          ends_at: "2026-09-21T08:00:00",
          recurrence: weekly,
          series_id: "series-1",
          tasks: [
            {
              id: "t1",
              title: "Write intro",
              priority: 2,
              effort_category: null,
              goal_id: null,
              life_area: "personal",
              due_date: null,
              estimated_minutes: null,
              completed_at: null,
            },
          ],
        })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(screen.getByText("Write intro")).toBeInTheDocument();
    expect(screen.getByTestId("repeat-chip")).toHaveTextContent(
      "↻ Mon, Wed, Fri",
    );
    expect(screen.getByText("Focus")).toBeInTheDocument();
  });

  it("completes a planned slot from the check circle", () => {
    const onComplete = vi.fn();
    render(
      <GridBlock
        block={makeBlock()}
        type="task"
        gridStartHour={8}
        now={new Date("2026-09-21T07:00:00")}
        onComplete={onComplete}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Mark as complete" }));

    expect(onComplete).toHaveBeenCalledWith("b1");
  });

  it("shows a solid gold tick on a done slot", () => {
    render(
      <GridBlock
        block={makeBlock({ status: "done" })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(screen.getByLabelText("Done")).toBeInTheDocument();
  });

  it("renders an ended planned slot as a quiet unanswered outline", () => {
    const { container } = render(
      <GridBlock
        block={makeBlock()}
        type="task"
        gridStartHour={8}
        now={new Date("2026-09-21T08:00:00")}
      />,
    );

    const block = container.firstChild as HTMLElement;
    expect(block.className).toMatch(/border-dashed/);
    expect(screen.getByText("Morning writing").className).toMatch(
      /line-through/,
    );
  });
});
