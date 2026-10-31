import { describe, expect, it } from "vitest";
import {
  MISSED_DETAIL_LABEL,
  MISSED_LABEL,
  occurrenceDayToken,
  repeatBadgeLabel,
  taskBadges,
} from "../lib/taskPresentation";

describe("recurring task presentation source", () => {
  it("formats the quiet repeat badge from the read label", () => {
    expect(repeatBadgeLabel({ repeat_label: "Daily" })).toBe("↻ Daily");
    expect(repeatBadgeLabel({ repeat_label: "Mon, Wed, Fri" })).toBe(
      "↻ Mon, Wed, Fri",
    );
  });

  it("has no repeat badge for a one-off or stopped row", () => {
    expect(repeatBadgeLabel({ repeat_label: null })).toBeNull();
    expect(repeatBadgeLabel({})).toBeNull();
  });

  it("includes the repeat badge and the Missed label in the shared badges", () => {
    const badges = taskBadges({
      status: "skipped",
      repeat_label: "Daily",
      missed: true,
    });

    expect(badges.find((badge) => badge.id === "repeat")?.label).toBe(
      "↻ Daily",
    );
    expect(badges.find((badge) => badge.id === "missed")?.label).toBe("Missed");
  });

  it("never labels a plain one-off task as repeating or Missed", () => {
    const badges = taskBadges({ status: "scheduled" });

    expect(badges.some((badge) => badge.id === "repeat")).toBe(false);
    expect(badges.some((badge) => badge.id === "missed")).toBe(false);
  });

  it("keeps the Missed copy quiet, factual and non-shaming", () => {
    expect(MISSED_LABEL).toBe("Missed");
    expect(MISSED_DETAIL_LABEL).toBe("Missed · no entry within 2 days");
  });
});

describe("the occurrence day token", () => {
  it("names the day of a row materialized from a series", () => {
    expect(
      occurrenceDayToken({
        series_id: "series-1",
        scheduled_date: "2026-10-27",
      }),
    ).toEqual({ label: "Tue, Oct 27", ariaLabel: "Occurrence on Tue, Oct 27" });
  });

  it("names the day once the repeat is removed: it is still one of several copies", () => {
    expect(
      occurrenceDayToken({
        series_id: "series-1",
        scheduled_date: "2026-10-27",
      })?.label,
    ).toBe("Tue, Oct 27");
  });

  it("names no day for a one-off task, even a scheduled one", () => {
    expect(occurrenceDayToken({ scheduled_date: "2026-10-27" })).toBeNull();
  });

  it("names no day when the row has no scheduled date", () => {
    expect(occurrenceDayToken({ series_id: "series-1" })).toBeNull();
  });
});
