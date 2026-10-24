import { describe, expect, it } from "vitest";
import { assignLanes, laneInsets, type LaneSpan } from "../../lib/blockLanes";

const MINUTE = 60_000;

function span(id: string, startMinute: number, endMinute: number): LaneSpan {
  return {
    id,
    start: startMinute * MINUTE,
    end: endMinute * MINUTE,
  };
}

describe("assignLanes", () => {
  it("gives a lone block lane 0 of 1", () => {
    const placements = assignLanes([span("a", 480, 525)]);
    expect(placements.get("a")).toEqual({ lane: 0, laneCount: 1 });
  });

  it("puts two blocks on the same window side by side", () => {
    // The staging bug: two blocks booked 08:00-08:45 on the same day. Ties are
    // ordered by id so the layout never flips between renders.
    const placements = assignLanes([
      span("manual", 480, 525),
      span("ai", 480, 525),
    ]);
    expect(placements.get("ai")).toEqual({ lane: 0, laneCount: 2 });
    expect(placements.get("manual")).toEqual({ lane: 1, laneCount: 2 });
  });

  it("splits a partially overlapping pair and leaves the rest full width", () => {
    const placements = assignLanes([
      span("a", 480, 540), // 08:00-09:00
      span("b", 510, 570), // 08:30-09:30
      span("c", 600, 660), // 10:00-11:00, no overlap
    ]);
    expect(placements.get("a")).toEqual({ lane: 0, laneCount: 2 });
    expect(placements.get("b")).toEqual({ lane: 1, laneCount: 2 });
    expect(placements.get("c")).toEqual({ lane: 0, laneCount: 1 });
  });

  it("reuses a lane once the earlier block has ended", () => {
    const placements = assignLanes([
      span("a", 480, 510), // 08:00-08:30
      span("b", 480, 510), // 08:00-08:30
      span("c", 510, 540), // 08:30-09:00, starts exactly on the boundary
    ]);
    expect(placements.get("a")).toEqual({ lane: 0, laneCount: 2 });
    expect(placements.get("b")).toEqual({ lane: 1, laneCount: 2 });
    expect(placements.get("c")).toEqual({ lane: 0, laneCount: 1 });
  });

  it("keeps a three-way overlap three columns wide", () => {
    const placements = assignLanes([
      span("a", 480, 600),
      span("b", 480, 600),
      span("c", 480, 600),
    ]);
    expect(placements.get("a")?.laneCount).toBe(3);
    expect(placements.get("b")?.laneCount).toBe(3);
    expect(placements.get("c")?.laneCount).toBe(3);
    expect(
      new Set([
        placements.get("a")?.lane,
        placements.get("b")?.lane,
        placements.get("c")?.lane,
      ]),
    ).toEqual(new Set([0, 1, 2]));
  });

  it("gives a block with no known duration its own sliver instead of hiding it", () => {
    // A running focus session has `ends_at: null` and collapses to its start.
    const placements = assignLanes([span("a", 480, 480), span("b", 480, 480)]);
    expect(placements.get("a")?.laneCount).toBe(2);
    expect(placements.get("b")?.laneCount).toBe(2);
  });

  it("is deterministic regardless of input order", () => {
    const forward = assignLanes([span("a", 480, 525), span("b", 480, 525)]);
    const backward = assignLanes([span("b", 480, 525), span("a", 480, 525)]);
    expect(forward.get("a")).toEqual(backward.get("a"));
    expect(forward.get("b")).toEqual(backward.get("b"));
  });
});

describe("laneInsets", () => {
  it("keeps the existing inset for a full-width block", () => {
    expect(laneInsets(0, 1)).toEqual({ left: "52px", right: "8px" });
  });

  it("splits the lane area evenly for two columns", () => {
    expect(laneInsets(0, 2)).toEqual({
      left: "calc(52px + (100% - 60px) * 0)",
      right: "calc(8px + (100% - 60px) * 0.5)",
    });
    expect(laneInsets(1, 2)).toEqual({
      left: "calc(52px + (100% - 60px) * 0.5)",
      right: "calc(8px + (100% - 60px) * 0)",
    });
  });

  it("honours a custom gutter and clamps out-of-range lanes", () => {
    expect(laneInsets(0, 1, { gutter: 40, rightInset: 4 })).toEqual({
      left: "40px",
      right: "4px",
    });
    expect(laneInsets(7, 2)).toEqual(laneInsets(1, 2));
    expect(laneInsets(-3, 2)).toEqual(laneInsets(0, 2));
    expect(laneInsets(0, 0)).toEqual({ left: "52px", right: "8px" });
  });
});
