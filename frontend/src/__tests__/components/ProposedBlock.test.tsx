import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProposedBlock } from "../../components/ProposedBlock";
import type { ProposedBlock as ProposedBlockType } from "../../types/planner";

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

function makeBlock(
  overrides: Partial<ProposedBlockType> = {},
): ProposedBlockType {
  return {
    starts_at: "14:45",
    ends_at: "15:00",
    block_type: "break",
    effort_category: null,
    life_area: "work",
    task_ids: [],
    reasoning: "Short buffer before the next task.",
    is_existing_move: false,
    ...overrides,
  };
}

describe("ProposedBlock", () => {
  it("renders a 15-minute proposal at 15-minute grid height", () => {
    render(
      <ProposedBlock
        block={makeBlock()}
        index={0}
        status="pending"
        onAccept={vi.fn()}
        onReject={vi.fn()}
        selectedDate="2026-05-27"
      />,
    );

    expect(screen.getByRole("gridcell", { name: /14:45 - 15:00/ })).toHaveStyle(
      {
        height: "24px",
      },
    );
    expect(screen.getByText("Work")).toBeInTheDocument();
  });
});
