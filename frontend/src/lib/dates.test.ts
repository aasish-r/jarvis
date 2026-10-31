import { describe, expect, it, vi } from "vitest";
import {
  dowLabel,
  formatDayHeading,
  formatLocalDate,
  formatShortDay,
  formatRelative,
  getMonday,
  isValidIsoDate,
  mondayOf,
} from "./dates";

describe("formatLocalDate", () => {
  it("formats a date as local YYYY-MM-DD", () => {
    expect(formatLocalDate(new Date(2026, 8, 5))).toBe("2026-09-05");
  });
});

describe("getMonday", () => {
  it("returns the same day for a Monday", () => {
    expect(formatLocalDate(getMonday(new Date(2026, 8, 14)))).toBe(
      "2026-09-14",
    );
  });

  it("returns the preceding Monday for a Sunday", () => {
    expect(formatLocalDate(getMonday(new Date(2026, 8, 20)))).toBe(
      "2026-09-14",
    );
  });

  it("returns the preceding Monday mid-week", () => {
    expect(formatLocalDate(getMonday(new Date(2026, 8, 16)))).toBe(
      "2026-09-14",
    );
  });
});

describe("mondayOf", () => {
  it("returns the same date for a Monday", () => {
    expect(mondayOf("2026-09-14")).toBe("2026-09-14");
  });

  it("returns the preceding Monday for a Sunday", () => {
    expect(mondayOf("2026-09-20")).toBe("2026-09-14");
  });

  it("returns the preceding Monday mid-week", () => {
    expect(mondayOf("2026-09-16")).toBe("2026-09-14");
  });

  it("agrees with getMonday across a week", () => {
    for (let day = 14; day <= 20; day++) {
      const date = new Date(2026, 8, day);
      expect(mondayOf(formatLocalDate(date))).toBe(
        formatLocalDate(getMonday(date)),
      );
    }
  });
});

describe("isValidIsoDate", () => {
  it("accepts a real calendar date", () => {
    expect(isValidIsoDate("2026-09-20")).toBe(true);
    expect(isValidIsoDate("2026-02-28")).toBe(true);
  });

  it("rejects malformed strings", () => {
    expect(isValidIsoDate("2026-9-2")).toBe(false);
    expect(isValidIsoDate("20-09-2026")).toBe(false);
    expect(isValidIsoDate("not-a-date")).toBe(false);
    expect(isValidIsoDate("")).toBe(false);
  });

  it("rejects dates that roll over", () => {
    expect(isValidIsoDate("2026-13-01")).toBe(false);
    expect(isValidIsoDate("2026-02-30")).toBe(false);
  });
});

describe("dowLabel", () => {
  it("collapses the common masks", () => {
    expect(dowLabel("MTWTFSS")).toBe("every day");
    expect(dowLabel("MTWTF--")).toBe("weekdays");
    expect(dowLabel("-----SS")).toBe("weekends");
  });

  it("lists active initials for other masks", () => {
    expect(dowLabel("M-W-F--")).toBe("M, W, F");
    expect(dowLabel("----F--")).toBe("F");
  });

  it("falls back when no day is active", () => {
    expect(dowLabel("-------")).toBe("no days");
  });
});

describe("formatDayHeading", () => {
  it("labels today", () => {
    expect(formatDayHeading("2026-09-20", "2026-09-20")).toBe(
      "Today · Sunday, Sep 20",
    );
  });

  it("labels yesterday", () => {
    expect(formatDayHeading("2026-09-19", "2026-09-20")).toBe(
      "Yesterday · Saturday, Sep 19",
    );
  });

  it("labels recent days with a relative count", () => {
    expect(formatDayHeading("2026-09-16", "2026-09-20")).toBe(
      "Wednesday, Sep 16 · 4 days ago",
    );
  });

  it("falls back to the plain date for older days", () => {
    expect(formatDayHeading("2026-09-01", "2026-09-20")).toBe("Tuesday, Sep 1");
  });
});

describe("formatShortDay", () => {
  it("formats a compact weekday and month day", () => {
    expect(formatShortDay("2026-10-27")).toBe("Tue, Oct 27");
  });

  it("keeps the calendar day across the year boundary", () => {
    expect(formatShortDay("2027-01-01")).toBe("Fri, Jan 1");
  });
});

describe("formatRelative", () => {
  it("returns never for a missing timestamp", () => {
    expect(formatRelative(null)).toBe("never");
  });

  it("describes recent timestamps relative to now", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-10-21T12:00:00"));

    expect(formatRelative(new Date().toISOString())).toBe("just now");
    expect(formatRelative(new Date(Date.now() - 30_000).toISOString())).toBe(
      "just now",
    );
    expect(
      formatRelative(new Date(Date.now() - 5 * 60_000).toISOString()),
    ).toBe("5m ago");
    expect(
      formatRelative(new Date(Date.now() - 2 * 3_600_000).toISOString()),
    ).toBe("2h ago");
    const threeDaysAgo = new Date(Date.now() - 3 * 86_400_000);
    expect(formatRelative(threeDaysAgo.toISOString())).toBe(
      threeDaysAgo.toLocaleDateString(),
    );

    vi.useRealTimers();
  });
});
