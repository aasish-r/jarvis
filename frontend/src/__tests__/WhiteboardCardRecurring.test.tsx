import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WhiteboardCard } from "../viewComponents/WhiteboardCard";
import type { BoardCard } from "../types/whiteboard";

function card(overrides: Partial<BoardCard> = {}): BoardCard {
  return {
    task_id: "t1",
    reference: "T-1001",
    title: "Untitled card",
    zone: "today",
    life_area: "work",
    estimated_minutes: null,
    scheduled_date: null,
    scheduled_time: null,
    due_date: null,
    completed_at: null,
    deferred_count: 0,
    carried_days: 0,
    board_rank: null,
    note_color: null,
    added_by: "user",
    ...overrides,
  };
}

describe("WhiteboardCard recurring surface", () => {
  it("renders the quiet repeat badge on a recurring occurrence", () => {
    render(<WhiteboardCard card={card({ repeat_label: "Daily" })} />);

    expect(screen.getByText("↻ Daily")).toBeInTheDocument();
  });

  it("renders no repeat badge on a one-off card", () => {
    render(<WhiteboardCard card={card()} />);

    expect(screen.queryByText(/↻/)).not.toBeInTheDocument();
  });
});
