import { describe, expect, it } from "vitest";
import {
  cadenceLabel,
  changeFrequency,
  defaultRecurrence,
  isWeekdayPreset,
  normalizeRecurrence,
  validateRecurrence,
} from "../../lib/recurrence";
import type { RecurrenceInput } from "../../types/planner";

function rule(overrides: Partial<RecurrenceInput> = {}): RecurrenceInput {
  return {
    freq: "weekly",
    interval: 1,
    weekdays: [0, 2, 4],
    month_day: null,
    until: null,
    count: null,
    ...overrides,
  };
}

describe("cadenceLabel", () => {
  it("names a weekly weekday set", () => {
    expect(cadenceLabel(rule())).toBe("Mon, Wed, Fri");
  });

  it("names the Mon–Fri preset as Weekdays", () => {
    expect(cadenceLabel(rule({ weekdays: [0, 1, 2, 3, 4] }))).toBe("Weekdays");
    expect(isWeekdayPreset(rule({ weekdays: [0, 1, 2, 3, 4] }))).toBe(true);
  });

  it("names a daily cadence and its interval", () => {
    expect(cadenceLabel(rule({ freq: "daily", weekdays: [] }))).toBe(
      "Every day",
    );
    expect(
      cadenceLabel(rule({ freq: "daily", interval: 3, weekdays: [] })),
    ).toBe("Every 3 days");
  });

  it("names every-day weekly as Every day", () => {
    expect(cadenceLabel(rule({ weekdays: [0, 1, 2, 3, 4, 5, 6] }))).toBe(
      "Every day",
    );
  });

  it("names an every-N-weeks cadence", () => {
    expect(cadenceLabel(rule({ interval: 2, weekdays: [0] }))).toBe(
      "Every 2 weeks",
    );
  });

  it("names a monthly cadence with an ordinal", () => {
    expect(
      cadenceLabel(rule({ freq: "monthly", weekdays: [], month_day: 15 })),
    ).toBe("Monthly on the 15th");
    expect(
      cadenceLabel(rule({ freq: "monthly", weekdays: [], month_day: 1 })),
    ).toBe("Monthly on the 1st");
    expect(
      cadenceLabel(rule({ freq: "monthly", weekdays: [], month_day: 22 })),
    ).toBe("Monthly on the 22nd");
    expect(
      cadenceLabel(rule({ freq: "monthly", weekdays: [], month_day: 13 })),
    ).toBe("Monthly on the 13th");
  });
});

describe("validateRecurrence", () => {
  it("requires a weekday for a weekly rule", () => {
    expect(validateRecurrence(rule({ weekdays: [] }))).toBe(
      "Pick at least one weekday.",
    );
  });

  it("requires a valid day for a monthly rule", () => {
    const base = rule({ freq: "monthly", weekdays: [], month_day: null });
    expect(validateRecurrence(base)).toBe("Pick a day of the month (1–31).");
    expect(validateRecurrence({ ...base, month_day: 0 })).toBe(
      "Pick a day of the month (1–31).",
    );
    expect(validateRecurrence({ ...base, month_day: 32 })).toBe(
      "Pick a day of the month (1–31).",
    );
    expect(validateRecurrence({ ...base, month_day: 31 })).toBeNull();
  });

  it("bounds the interval to 1–52", () => {
    expect(validateRecurrence(rule({ interval: 0 }))).toBe(
      "Repeat interval must be between 1 and 52.",
    );
    expect(validateRecurrence(rule({ interval: 53 }))).toBe(
      "Repeat interval must be between 1 and 52.",
    );
    expect(validateRecurrence(rule({ interval: 52 }))).toBeNull();
  });

  it("requires a positive count when ending after N", () => {
    expect(validateRecurrence(rule({ count: 0 }))).toBe(
      "Ends after at least one time.",
    );
    expect(validateRecurrence(rule({ count: 5 }))).toBeNull();
  });
});

describe("defaultRecurrence", () => {
  it("seeds the weekday from the slot's date", () => {
    // 2026-09-21 is a Monday → index 0.
    expect(defaultRecurrence("2026-09-21")).toEqual({
      freq: "weekly",
      interval: 1,
      weekdays: [0],
      month_day: null,
      until: null,
      count: null,
    });
  });

  it("returns an empty weekday set without a date", () => {
    expect(defaultRecurrence().weekdays).toEqual([]);
  });
});

describe("changeFrequency and normalizeRecurrence", () => {
  it("clears weekdays for daily and monthly rules", () => {
    const daily = changeFrequency(rule(), "daily");
    expect(daily.freq).toBe("daily");
    expect(daily.weekdays).toEqual([]);
    expect(daily.month_day).toBeNull();

    const monthly = changeFrequency(rule(), "monthly", "2026-09-21");
    expect(monthly.freq).toBe("monthly");
    expect(monthly.weekdays).toEqual([]);
    expect(monthly.month_day).toBe(21);
  });

  it("seeds a weekday when switching back to weekly", () => {
    const weekly = changeFrequency(
      rule({ freq: "daily", weekdays: [] }),
      "weekly",
      "2026-09-21",
    );
    expect(weekly.weekdays).toEqual([0]);
  });

  it("sorts and de-duplicates weekdays", () => {
    const normalized = normalizeRecurrence(rule({ weekdays: [4, 0, 4, 2] }));
    expect(normalized.weekdays).toEqual([0, 2, 4]);
  });
});
