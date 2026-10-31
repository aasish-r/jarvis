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

  it("names the occurrence's own day so two cards cannot be confused", () => {
    render(
      <>
        <WhiteboardCard
          card={card({
            task_id: "carried",
            title: "Work out",
            repeat_label: "Daily",
            series_id: "series-1",
            scheduled_date: "2026-10-27",
            carried_days: 1,
          })}
        />
        <WhiteboardCard
          card={card({
            task_id: "today",
            title: "Work out",
            repeat_label: "Daily",
            series_id: "series-1",
            scheduled_date: "2026-10-28",
          })}
        />
      </>,
    );

    expect(screen.getByText("Tue, Oct 27")).toBeInTheDocument();
    expect(screen.getByText("Wed, Oct 28")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Occurrence on Tue, Oct 27"),
    ).toBeInTheDocument();
    expect(screen.getByText("carried 1 day")).toBeInTheDocument();
  });

  it("still names the day once the repeat is removed", () => {
    render(
      <WhiteboardCard
        card={card({
          title: "Old habit",
          repeat_label: null,
          series_id: "series-1",
          scheduled_date: "2026-10-27",
        })}
      />,
    );

    expect(screen.getByText("Tue, Oct 27")).toBeInTheDocument();
  });

  it("names no day on a one-off card even when it is scheduled", () => {
    render(
      <WhiteboardCard
        card={card({ title: "Pick up parcel", scheduled_date: "2026-10-27" })}
      />,
    );

    expect(screen.queryByText("Tue, Oct 27")).not.toBeInTheDocument();
  });
});
