import { describe, expect, it } from "vitest";
import {
  addMinutesToTime,
  formatElapsed,
  formatTimeRange,
  humanize,
  slotEnd,
  timePart,
} from "./plannerSlots";

describe("timePart", () => {
  it("extracts the time from an ISO datetime", () => {
    expect(timePart("2026-09-20T09:05:00")).toBe("09:05");
  });

  it("passes through a bare time", () => {
    expect(timePart("09:05")).toBe("09:05");
  });
});

describe("slotEnd", () => {
  it("adds a duration and returns an ISO datetime", () => {
    expect(slotEnd("2026-09-20", "09:00", 45)).toBe("2026-09-20T09:45:00");
  });

  it("wraps past midnight", () => {
    expect(slotEnd("2026-09-20", "23:30", 60)).toBe("2026-09-20T00:30:00");
  });

  it("matches addMinutesToTime for the time portion", () => {
    expect(slotEnd("2026-09-20", "14:15", 90)).toBe(
      `2026-09-20T${addMinutesToTime("14:15", 90)}:00`,
    );
  });
});

describe("humanize", () => {
  it("replaces underscores with spaces", () => {
    expect(humanize("in_progress")).toBe("in progress");
    expect(humanize("foo_bar_baz")).toBe("foo bar baz");
  });

  it("leaves tokens without underscores untouched", () => {
    expect(humanize("breakfast")).toBe("breakfast");
  });
});

describe("formatTimeRange", () => {
  it("formats a range from ISO datetimes", () => {
    expect(formatTimeRange("2026-09-20T09:00:00", "2026-09-20T10:30:00")).toBe(
      "09:00 – 10:30",
    );
  });

  it("formats a range from bare times", () => {
    expect(formatTimeRange("09:00", "10:30")).toBe("09:00 – 10:30");
  });

  it("returns the start alone when there is no end", () => {
    expect(formatTimeRange("2026-09-20T09:00:00", null)).toBe("09:00");
    expect(formatTimeRange("09:00", undefined)).toBe("09:00");
  });
});

describe("formatElapsed", () => {
  it("formats zero-padded minutes and seconds", () => {
    expect(
      formatElapsed("2026-09-20T10:00:00", new Date(2026, 8, 20, 10, 5, 3)),
    ).toBe("05:03");
  });

  it("clamps a future start to zero", () => {
    expect(
      formatElapsed("2026-09-20T10:00:00", new Date(2026, 8, 20, 9, 0, 0)),
    ).toBe("00:00");
  });

  it("keeps counting past an hour", () => {
    expect(
      formatElapsed("2026-09-20T10:00:00", new Date(2026, 8, 20, 11, 15, 0)),
    ).toBe("75:00");
  });
});
