import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TimeGrid } from "../../components/TimeGrid";
import type { TimeBlockOut } from "../../types/planner";

vi.mock("../../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({ tasks: [], loading: false, error: null }),
}));

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "block-1",
    title: "Demo · Ship the coaching project",
    starts_at: "2026-05-28T08:00:00",
    ends_at: "2026-05-28T08:45:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

function blockCells(container: HTMLElement) {
  return Array.from(
    container.querySelectorAll<HTMLElement>('[role="gridcell"]'),
  );
}

beforeEach(() => {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: vi.fn().mockReturnValue({ matches: false }),
  });
});

describe("TimeGrid overlap lanes", () => {
  it("keeps a lone block full width", () => {
    const { container } = render(
      <TimeGrid
        scheduledBlocks={[makeBlock()]}
        gcalEvents={[]}
        selectedDate="2026-05-28"
      />,
    );

    const [only] = blockCells(container);
    expect(only.style.left).toBe("52px");
    expect(only.style.right).toBe("8px");
  });

  it("splits two blocks booked at the same time into side-by-side lanes", () => {
    // The staging bug: a manual block and an AI block both at 08:00-08:45 were
    // painted on top of each other. Ids order the tie, so "a-" is the left one.
    const { container } = render(
      <TimeGrid
        scheduledBlocks={[
          makeBlock({ id: "a-manual" }),
          makeBlock({
            id: "b-ai",
            title: "Admin Block",
            source: "ai",
            status: "planned",
          }),
        ]}
        gcalEvents={[]}
        selectedDate="2026-05-28"
      />,
    );

    const cells = blockCells(container);
    expect(cells).toHaveLength(2);
    expect(cells[0].style.left).toBe("calc(52px + (100% - 60px) * 0)");
    expect(cells[0].style.right).toBe("calc(8px + (100% - 60px) * 0.5)");
    expect(cells[1].style.left).toBe("calc(52px + (100% - 60px) * 0.5)");
    expect(cells[1].style.right).toBe("calc(8px + (100% - 60px) * 0)");
  });

  it("leaves a block alone when it does not share a window", () => {
    const { container } = render(
      <TimeGrid
        scheduledBlocks={[
          makeBlock({ id: "morning" }),
          makeBlock({
            id: "afternoon",
            starts_at: "2026-05-28T15:00:00",
            ends_at: "2026-05-28T16:00:00",
          }),
        ]}
        gcalEvents={[]}
        selectedDate="2026-05-28"
      />,
    );

    for (const cell of blockCells(container)) {
      expect(cell.style.left).toBe("52px");
      expect(cell.style.right).toBe("8px");
    }
  });
});
