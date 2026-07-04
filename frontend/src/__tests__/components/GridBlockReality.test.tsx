import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GridBlock } from "../../components/GridBlock";
import type { PlannerTimeBlock, RealityBlock } from "../../types/api";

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

function makeReality(overrides: Partial<RealityBlock> = {}): RealityBlock {
  return {
    opens: [
      {
        at: "2026-07-03T09:10:00.000Z",
        label: "slack.com",
        duration_seconds: 45,
        big: false,
      },
      {
        at: "2026-07-03T10:05:00.000Z",
        label: "twitter.com",
        duration_seconds: 480,
        big: true,
      },
    ],
    small_count: 1,
    small_seconds: 45,
    big_count: 1,
    big_seconds: 480,
    total_lost_seconds: 525,
    total_opens: 2,
    focused_seconds: 6675,
    planned_seconds: 7200,
    ...overrides,
  };
}

function makeBlock(
  overrides: Partial<PlannerTimeBlock> = {},
): PlannerTimeBlock {
  return {
    id: "b1",
    title: "Deep work",
    starts_at: "2026-07-03T09:00:00.000Z",
    ends_at: "2026-07-03T11:00:00.000Z",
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

describe("GridBlock reality overlay", () => {
  it("renders the summary chip when reality is present", () => {
    render(
      <GridBlock
        block={makeBlock({ reality: makeReality() })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(screen.getByTestId("reality-chip")).toHaveTextContent("9m");
  });

  it("renders one tick per open", () => {
    const { container } = render(
      <GridBlock
        block={makeBlock({ reality: makeReality() })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(
      container.querySelectorAll("[data-testid='reality-tick']"),
    ).toHaveLength(2);
  });

  it("renders stripes for big opens only", () => {
    const { container } = render(
      <GridBlock
        block={makeBlock({ reality: makeReality() })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(
      container.querySelectorAll("[data-testid='reality-stripe']"),
    ).toHaveLength(1);
  });

  it("renders no overlay when reality is null", () => {
    const { container } = render(
      <GridBlock
        block={makeBlock({ reality: null })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(container.querySelector("[data-testid='reality-tick']")).toBeNull();
    expect(container.querySelector("[data-testid='reality-chip']")).toBeNull();
  });

  it("renders a 0m chip for zero-opens reality", () => {
    render(
      <GridBlock
        block={makeBlock({
          reality: makeReality({
            opens: [],
            small_count: 0,
            small_seconds: 0,
            big_count: 0,
            big_seconds: 0,
            total_lost_seconds: 0,
            total_opens: 0,
          }),
        })}
        type="task"
        gridStartHour={8}
      />,
    );

    expect(screen.getByTestId("reality-chip")).toHaveTextContent("0m");
  });
});
