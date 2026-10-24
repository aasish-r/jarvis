import { describe, expect, it } from "vitest";
import {
  SLOT_STATUSES,
  SLOT_STATUS_TRANSITIONS,
  blockEnd,
  canComplete,
  canDrag,
  canEdit,
  canReopen,
  canTransition,
  hasOutcome,
  isCancelled,
  isResolved,
  isRunning,
  isUnanswered,
  slotStatusLabel,
} from "../../lib/slotStatus";
import type { SlotStatus, TimeBlockOut } from "../../types/planner";

const NOW = new Date("2026-09-20T12:00:00");

function makeBlock(
  status: SlotStatus,
  overrides: Partial<TimeBlockOut> = {},
): TimeBlockOut {
  return {
    id: "block-1",
    title: "Deep work",
    starts_at: "2026-09-20T10:00:00",
    ends_at: "2026-09-20T11:00:00",
    block_type: "focus",
    source: "manual",
    status,
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

interface MatrixRow {
  status: SlotStatus;
  canComplete: boolean;
  canReopen: boolean;
  canDrag: boolean;
  canEdit: boolean;
}

const MATRIX: MatrixRow[] = [
  {
    status: "planned",
    canComplete: true,
    canReopen: false,
    canDrag: true,
    canEdit: true,
  },
  {
    status: "in_progress",
    canComplete: false,
    canReopen: false,
    canDrag: false,
    canEdit: false,
  },
  {
    status: "done",
    canComplete: false,
    canReopen: true,
    canDrag: false,
    canEdit: true,
  },
  {
    status: "missed",
    canComplete: true,
    canReopen: false,
    canDrag: false,
    canEdit: true,
  },
  {
    status: "cancelled",
    canComplete: false,
    canReopen: false,
    canDrag: false,
    canEdit: true,
  },
];

describe("slot status matrix", () => {
  it.each(MATRIX)("$status", (row) => {
    const block = makeBlock(row.status);

    expect(canComplete(block)).toBe(row.canComplete);
    expect(canReopen(block)).toBe(row.canReopen);
    expect(canDrag(block)).toBe(row.canDrag);
    expect(canEdit(block)).toBe(row.canEdit);
  });

  it("lists every status exactly once", () => {
    expect(SLOT_STATUSES).toEqual(MATRIX.map((row) => row.status));
  });
});

describe("the running-end rule", () => {
  it("runs an in_progress block's span to now", () => {
    const running = makeBlock("in_progress", {
      starts_at: "2026-09-20T11:00:00",
      ends_at: null,
    });

    expect(blockEnd(running, NOW)).toBe(NOW.toISOString());
    expect(isRunning(running)).toBe(true);
  });

  it("uses the stored end for every other status", () => {
    const done = makeBlock("done");

    expect(blockEnd(done, NOW)).toBe("2026-09-20T11:00:00");
  });

  it("falls back to the start for a block with no end", () => {
    const openEnded = makeBlock("planned", { ends_at: null });

    expect(blockEnd(openEnded, NOW)).toBe("2026-09-20T10:00:00");
  });
});

describe("resolved statuses", () => {
  it("treats done, missed and cancelled as resolved", () => {
    expect(isResolved(makeBlock("done"))).toBe(true);
    expect(isResolved(makeBlock("missed"))).toBe(true);
    expect(isResolved(makeBlock("cancelled"))).toBe(true);
    expect(isResolved(makeBlock("planned"))).toBe(false);
    expect(isResolved(makeBlock("in_progress"))).toBe(false);
  });

  it("distinguishes a recorded outcome from a cancellation", () => {
    expect(hasOutcome(makeBlock("done"))).toBe(true);
    expect(hasOutcome(makeBlock("missed"))).toBe(true);
    expect(hasOutcome(makeBlock("cancelled"))).toBe(false);
    expect(isCancelled(makeBlock("cancelled"))).toBe(true);
    expect(isCancelled(makeBlock("missed"))).toBe(false);
  });
});

describe("the drag rule", () => {
  it("only a planned block may move or resize", () => {
    expect(canDrag(makeBlock("planned"))).toBe(true);
    expect(canDrag(makeBlock("done"))).toBe(false);
    expect(canDrag(makeBlock("missed"))).toBe(false);
    expect(canDrag(makeBlock("cancelled"))).toBe(false);
    expect(canDrag(makeBlock("in_progress"))).toBe(false);
  });

  it("keeps a cancelled block openable even though it cannot move", () => {
    const cancelled = makeBlock("cancelled");

    expect(canDrag(cancelled)).toBe(false);
    expect(canEdit(cancelled)).toBe(true);
  });
});

describe("the done reopen", () => {
  it("allows a done block, but not a missed one, to reopen", () => {
    expect(canReopen(makeBlock("done"))).toBe(true);
    expect(canReopen(makeBlock("missed"))).toBe(false);
    expect(canTransition("done", "planned")).toBe(true);
    expect(canTransition("planned", "done")).toBe(true);
  });
});

describe("the tick's completion rule", () => {
  it("completes a planned or legacy missed block", () => {
    expect(canComplete(makeBlock("planned"))).toBe(true);
    expect(canComplete(makeBlock("missed"))).toBe(true);
    expect(canComplete(makeBlock("done"))).toBe(false);
    expect(canComplete(makeBlock("cancelled"))).toBe(false);
    expect(canComplete(makeBlock("in_progress"))).toBe(false);
  });
});

describe("isUnanswered (derived missed)", () => {
  it("is a planned block whose own end has passed", () => {
    expect(isUnanswered(makeBlock("planned"), NOW)).toBe(true);
  });

  it("is not the block at the instant it ends", () => {
    const endsAt = "2026-09-20T11:00:00";

    expect(isUnanswered(makeBlock("planned"), new Date(endsAt))).toBe(false);
    expect(
      isUnanswered(
        makeBlock("planned"),
        new Date(new Date(endsAt).getTime() + 1),
      ),
    ).toBe(true);
  });

  it("requires an end and a planned status", () => {
    expect(isUnanswered(makeBlock("planned", { ends_at: null }), NOW)).toBe(
      false,
    );
    expect(
      isUnanswered(makeBlock("planned", { ends_at: "not-a-date" }), NOW),
    ).toBe(false);
    expect(isUnanswered(makeBlock("done"), NOW)).toBe(false);
    expect(isUnanswered(makeBlock("missed"), NOW)).toBe(false);
    expect(isUnanswered(makeBlock("cancelled"), NOW)).toBe(false);
    expect(isUnanswered(makeBlock("in_progress"), NOW)).toBe(false);
  });
});

describe("transitions and labels", () => {
  it("never transitions a status to itself and ends at cancelled", () => {
    for (const from of SLOT_STATUSES) {
      expect(canTransition(from, from)).toBe(false);
    }
    expect(SLOT_STATUS_TRANSITIONS.cancelled).toEqual([]);
  });

  it("labels statuses and humanizes unknown values", () => {
    expect(slotStatusLabel("in_progress")).toBe("In progress");
    expect(slotStatusLabel("done")).toBe("Done");
    expect(slotStatusLabel("needs_review")).toBe("needs review");
  });
});
