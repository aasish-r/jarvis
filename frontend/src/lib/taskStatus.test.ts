import { describe, expect, it } from "vitest";
import {
  TASK_STATUSES,
  TASK_STATUS_LABELS,
  TASK_STATUS_TRANSITIONS,
  canTransition,
  isTerminalStatus,
  reactivateStatus,
  taskStatusLabel,
} from "./taskStatus";

describe("TASK_STATUS_TRANSITIONS", () => {
  it("keys every board status", () => {
    expect([...TASK_STATUSES].sort()).toEqual(
      Object.keys(TASK_STATUS_TRANSITIONS).sort(),
    );
  });

  it("never allows pending_review as a target", () => {
    for (const from of TASK_STATUSES) {
      expect(canTransition(from, "pending_review")).toBe(false);
    }
  });

  it("lets pending_review exit only to confirmed or skipped", () => {
    expect(TASK_STATUS_TRANSITIONS.pending_review).toEqual([
      "confirmed",
      "skipped",
    ]);
    for (const to of TASK_STATUSES) {
      expect(canTransition("pending_review", to)).toBe(
        to === "confirmed" || to === "skipped",
      );
    }
  });

  it("matches the frozen table for every ordered pair", () => {
    for (const from of TASK_STATUSES) {
      for (const to of TASK_STATUSES) {
        const expected =
          TASK_STATUS_TRANSITIONS[from].includes(to) && from !== to;
        expect(canTransition(from, to)).toBe(expected);
      }
    }
  });

  it("rejects same-status transitions", () => {
    for (const status of TASK_STATUSES) {
      expect(canTransition(status, status)).toBe(false);
    }
  });

  it("allows the core lifecycle edges", () => {
    expect(canTransition("confirmed", "scheduled")).toBe(true);
    expect(canTransition("scheduled", "in_progress")).toBe(true);
    expect(canTransition("in_progress", "done")).toBe(true);
    expect(canTransition("scheduled", "skipped")).toBe(true);
    expect(canTransition("done", "in_progress")).toBe(true);
    expect(canTransition("skipped", "confirmed")).toBe(true);
  });
});

describe("taskStatusLabel", () => {
  it("labels every status", () => {
    expect(TASK_STATUS_LABELS).toEqual({
      pending_review: "Pending review",
      confirmed: "Confirmed",
      scheduled: "Scheduled",
      in_progress: "In progress",
      done: "Done",
      skipped: "Skipped",
    });
    for (const status of TASK_STATUSES) {
      expect(taskStatusLabel(status)).toBe(TASK_STATUS_LABELS[status]);
    }
  });

  it("humanizes an unknown status", () => {
    expect(taskStatusLabel("on_hold")).toBe("on hold");
  });
});

describe("reactivateStatus", () => {
  it("returns scheduled when the task has a scheduled date", () => {
    expect(reactivateStatus({ scheduled_date: "2026-09-16" })).toBe(
      "scheduled",
    );
  });

  it("returns confirmed when the task has no scheduled date", () => {
    expect(reactivateStatus({ scheduled_date: null })).toBe("confirmed");
    expect(reactivateStatus({})).toBe("confirmed");
  });
});

describe("isTerminalStatus", () => {
  it("is true for done and skipped", () => {
    expect(isTerminalStatus("done")).toBe(true);
    expect(isTerminalStatus("skipped")).toBe(true);
  });

  it("is false for the active statuses", () => {
    for (const status of TASK_STATUSES) {
      if (status === "done" || status === "skipped") continue;
      expect(isTerminalStatus(status)).toBe(false);
    }
  });
});
