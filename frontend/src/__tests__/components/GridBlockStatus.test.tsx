import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GridBlock } from "../../components/GridBlock";
import type { PlannerTimeBlock } from "../../types/api";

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

function makeBlock(status: PlannerTimeBlock["status"]): PlannerTimeBlock {
  return {
    id: "b1",
    title: "Deep work",
    starts_at: "2026-07-03T09:00:00",
    ends_at: "2026-07-03T10:00:00",
    block_type: "focus",
    source: "manual",
    status,
    life_area: "personal",
    effort_category: null,
    notes: null,
    goal: null,
    tasks: [],
  };
}

describe("GridBlock status cue", () => {
  it("renders a checkmark for done", () => {
    render(
      <GridBlock block={makeBlock("done")} type="task" gridStartHour={8} />,
    );

    expect(screen.getByLabelText(/done/i)).toBeInTheDocument();
  });

  it("applies strikethrough for missed", () => {
    render(
      <GridBlock block={makeBlock("missed")} type="task" gridStartHour={8} />,
    );

    expect(screen.getByText("Deep work").className).toMatch(/line-through/);
  });

  it("renders no cue for planned", () => {
    render(
      <GridBlock block={makeBlock("planned")} type="task" gridStartHour={8} />,
    );

    expect(screen.queryByLabelText(/done/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/missed/i)).not.toBeInTheDocument();
  });
});
