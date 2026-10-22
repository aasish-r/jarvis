import { describe, expect, it } from "vitest";
import { formatDayHeading, mondayOf } from "../../lib/dates";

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
