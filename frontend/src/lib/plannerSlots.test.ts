import { describe, expect, it } from "vitest";
import {
  addMinutesToTime,
  addMinutesToWallClock,
  formatElapsed,
  formatTimeRange,
  humanize,
  localDate,
  localTime,
  slotEnd,
  timePart,
  timeRangeOf,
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

describe("timeRangeOf", () => {
  it("reads the range straight from a block", () => {
    expect(
      timeRangeOf({
        starts_at: "2026-09-20T09:00:00",
        ends_at: "2026-09-20T10:30:00",
      }),
    ).toBe("09:00 – 10:30");
  });

  it("returns the start alone for an open-ended block", () => {
    expect(
      timeRangeOf({ starts_at: "2026-09-20T09:00:00", ends_at: null }),
    ).toBe("09:00");
  });
});

describe("localDate", () => {
  it("takes the local date from an ISO wall clock", () => {
    expect(localDate("2026-09-20T09:05:00")).toBe("2026-09-20");
    expect(localDate("2026-09-20")).toBe("2026-09-20");
  });

  it("returns null for a missing or too-short value", () => {
    expect(localDate(null)).toBeNull();
    expect(localDate(undefined)).toBeNull();
    expect(localDate("2026-09")).toBeNull();
  });
});

describe("localTime", () => {
  it("takes the HH:MM from an ISO wall clock", () => {
    expect(localTime("2026-09-20T09:05:00")).toBe("09:05");
  });

  it("rejects a bare time or a date-only value", () => {
    expect(localTime("09:05")).toBeNull();
    expect(localTime("2026-09-20")).toBeNull();
    expect(localTime(null)).toBeNull();
  });
});

describe("addMinutesToWallClock", () => {
  it("adds minutes without a timezone round-trip", () => {
    expect(addMinutesToWallClock("2026-09-20T10:00:00", 60)).toBe(
      "2026-09-20T11:00:00",
    );
  });

  it("rolls forward over midnight", () => {
    expect(addMinutesToWallClock("2026-09-20T23:30:00", 60)).toBe(
      "2026-09-21T00:30:00",
    );
  });

  it("rolls backward over midnight", () => {
    expect(addMinutesToWallClock("2026-09-20T00:15:00", -30)).toBe(
      "2026-09-19T23:45:00",
    );
  });

  it("shifts the local day by whole days", () => {
    expect(addMinutesToWallClock("2026-09-20T10:00:00", 24 * 60)).toBe(
      "2026-09-21T10:00:00",
    );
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
