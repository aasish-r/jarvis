import { describe, expect, it } from "vitest";
import {
  ZONE_DROP_PREFIX,
  pickBoardCollision,
  resolveBoardDrop,
} from "../../lib/boardDrop";
import type { BoardCard, BoardZone, BoardZones } from "../../types/whiteboard";

function card(overrides: Partial<BoardCard> = {}): BoardCard {
  return {
    task_id: "t1",
    reference: "T-1001",
    title: "A note",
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

function zones(
  overrides: Partial<Record<BoardZone, BoardCard[]>> = {},
): BoardZones {
  return {
    today: [],
    this_week: [],
    someday: [],
    crossed_off: [],
    ...overrides,
  };
}

const zoneId = (zone: BoardZone) => `${ZONE_DROP_PREFIX}${zone}`;

describe("pickBoardCollision", () => {
  it("prefers the card under the pointer over its zone", () => {
    expect(
      pickBoardCollision([{ id: zoneId("today") }, { id: "card-1" }]),
    ).toEqual([{ id: "card-1" }]);
  });

  it("keeps the zone when no card is under the pointer", () => {
    const collisions = [{ id: zoneId("this_week") }];

    expect(pickBoardCollision(collisions)).toEqual(collisions);
  });

  it("leaves an empty list empty, so a release off every zone is a no-op", () => {
    expect(pickBoardCollision([])).toEqual([]);
  });
});

describe("resolveBoardDrop", () => {
  it("moves a note from TODAY to the SOMEDAY section", () => {
    const note = card({ task_id: "a", zone: "today" });
    const parked = card({ task_id: "p1", zone: "someday", title: "Parked" });

    const drop = resolveBoardDrop({
      zones: zones({ today: [note], someday: [parked] }),
      card: note,
      overId: zoneId("someday"),
    });

    expect(drop).toEqual({ kind: "place", zone: "someday" });
  });

  it("moves a SOMEDAY note to TODAY, below the card it lands over", () => {
    const first = card({ task_id: "first", title: "First" });
    const third = card({ task_id: "third", title: "Third" });
    const note = card({ task_id: "parked", zone: "someday" });

    const drop = resolveBoardDrop({
      zones: zones({ today: [first, third], someday: [note] }),
      card: note,
      overId: "third",
    });

    expect(drop).toEqual({
      kind: "place",
      zone: "today",
      neighbours: { beforeTaskId: "third", afterTaskId: "first" },
    });
  });

  it("reorders inside TODAY by dropping onto another TODAY card", () => {
    const a = card({ task_id: "a" });
    const b = card({ task_id: "b" });
    const c = card({ task_id: "c" });

    const drop = resolveBoardDrop({
      zones: zones({ today: [a, b, c] }),
      card: c,
      overId: "b",
    });

    expect(drop).toEqual({
      kind: "place",
      zone: "today",
      neighbours: { beforeTaskId: "b", afterTaskId: "a" },
    });
  });

  it("moves a TODAY note to the end when dropped on TODAY's own panel", () => {
    const a = card({ task_id: "a" });
    const b = card({ task_id: "b" });

    const drop = resolveBoardDrop({
      zones: zones({ today: [a, b] }),
      card: b,
      overId: zoneId("today"),
    });

    expect(drop).toEqual({
      kind: "place",
      zone: "today",
      neighbours: { beforeTaskId: undefined, afterTaskId: "a" },
    });
  });

  it("crosses a note off when it is dropped on the CROSSED OFF section", () => {
    const note = card({ task_id: "a", zone: "this_week" });

    const drop = resolveBoardDrop({
      zones: zones({ this_week: [note] }),
      card: note,
      overId: zoneId("crossed_off"),
    });

    expect(drop).toEqual({ kind: "complete" });
  });

  it("ignores a drop into the note's own section outside TODAY", () => {
    const note = card({ task_id: "a", zone: "someday" });

    expect(
      resolveBoardDrop({
        zones: zones({ someday: [note] }),
        card: note,
        overId: zoneId("someday"),
      }),
    ).toBeNull();
  });

  it("ignores dropping a note onto itself", () => {
    const note = card({ task_id: "a" });

    expect(
      resolveBoardDrop({
        zones: zones({ today: [note] }),
        card: note,
        overId: "a",
      }),
    ).toBeNull();
  });

  it("ignores a released drag with no target", () => {
    const note = card({ task_id: "a" });

    expect(
      resolveBoardDrop({
        zones: zones({ today: [note] }),
        card: note,
        overId: null,
      }),
    ).toBeNull();
  });

  it("never drags a crossed-off note back out", () => {
    const done = card({ task_id: "a", zone: "crossed_off" });

    expect(
      resolveBoardDrop({
        zones: zones({ crossed_off: [done] }),
        card: done,
        overId: zoneId("today"),
      }),
    ).toBeNull();
  });

  it("ignores an unknown droppable", () => {
    const note = card({ task_id: "a" });

    expect(
      resolveBoardDrop({
        zones: zones({ today: [note] }),
        card: note,
        overId: "something-else",
      }),
    ).toBeNull();
    expect(
      resolveBoardDrop({
        zones: zones({ today: [note] }),
        card: note,
        overId: `${ZONE_DROP_PREFIX}not-a-zone`,
      }),
    ).toBeNull();
  });
});
