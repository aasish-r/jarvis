import { describe, expect, it } from "vitest";
import {
  cadenceLabel,
  changeFrequency,
  changeToQuota,
  defaultRecurrence,
  isQuotaRule,
  isWeekdayPreset,
  normalizeRecurrence,
  quotaLandingLabel,
  recurrenceEditorInput,
  withQuotaPeriod,
  recurrenceEquals,
  repeatDisplayLabel,
  taskRepeatPayload,
  validateRecurrence,
  withQuotaTarget,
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

describe("task repeat wire payload", () => {
  it("sends only the fields that apply to a daily rule", () => {
    const payload = taskRepeatPayload(
      rule({ freq: "daily", weekdays: [], month_day: null }),
    );

    expect(payload).toEqual({ freq: "daily", interval: 1 });
    expect(payload).not.toHaveProperty("weekdays");
    expect(payload).not.toHaveProperty("month_day");
  });

  it("keeps a sorted weekday list for a weekly rule", () => {
    expect(taskRepeatPayload(rule({ weekdays: [4, 0, 4] }))).toEqual({
      freq: "weekly",
      interval: 1,
      weekdays: [0, 4],
    });
  });

  it("sends the day of month for a monthly rule without a mask", () => {
    const payload = taskRepeatPayload(
      rule({ freq: "monthly", weekdays: [], month_day: 1 }),
    );

    expect(payload).toEqual({ freq: "monthly", interval: 1, month_day: 1 });
    expect(payload).not.toHaveProperty("weekdays");
  });

  it("carries the selected end condition and omits an unset one", () => {
    expect(
      taskRepeatPayload(rule({ until: "2026-12-31", count: null })),
    ).toMatchObject({ until: "2026-12-31" });
    expect(taskRepeatPayload(rule({ until: null, count: 10 }))).toMatchObject({
      count: 10,
    });
    const never = taskRepeatPayload(rule());
    expect(never).not.toHaveProperty("until");
    expect(never).not.toHaveProperty("count");
  });

  it("strips the read-only anchor dates when seeding the editor", () => {
    const read = {
      ...rule(),
      start_date: "2026-09-21",
      end_date: "2027-01-01",
    };
    expect(recurrenceEditorInput(read)).toEqual(rule());
  });
});

// --- T3 (#275): the quota cadence in the shared repeat vocabulary -----------

function quota(overrides: Partial<RecurrenceInput> = {}): RecurrenceInput {
  return changeToQuota(rule(overrides));
}

describe("quota cadence", () => {
  it("switches a date-set rule to a weekly quota defaulting to 3", () => {
    const converted = quota();

    expect(converted).toMatchObject({
      cadence: "quota",
      period: "week",
      target_count: 3,
      weekdays: [],
      month_day: null,
    });
    expect(isQuotaRule(converted)).toBe(true);
    expect(isQuotaRule(rule())).toBe(false);
  });

  it("keeps a valid existing target when switching to quota", () => {
    expect(quota({ target_count: 5 }).target_count).toBe(5);
  });

  it("labels a quota as N times a week", () => {
    expect(cadenceLabel(quota())).toBe("3 times a week");
    expect(cadenceLabel(quota({ target_count: 1 }))).toBe("1 time a week");
    expect(cadenceLabel(quota({ target_count: 7 }))).toBe("7 times a week");
  });

  it("clamps the target stepper to 1–7", () => {
    expect(withQuotaTarget(quota(), 0).target_count).toBe(1);
    expect(withQuotaTarget(quota(), 9).target_count).toBe(7);
    expect(withQuotaTarget(quota(), 4).target_count).toBe(4);
  });

  it("validates the target instead of a weekday mask", () => {
    expect(
      validateRecurrence({ ...rule(), cadence: "quota", target_count: 0 }),
    ).toBe("Pick between 1 and 7 times a week.");
    expect(validateRecurrence(quota({ target_count: 3 }))).toBeNull();
  });

  it("sends only the quota fields on the wire", () => {
    const payload = taskRepeatPayload(quota({ target_count: 3 }));

    expect(payload).toEqual({
      cadence: "quota",
      period: "week",
      target_count: 3,
    });
    expect(payload).not.toHaveProperty("weekdays");
    expect(payload).not.toHaveProperty("month_day");
    expect(payload).not.toHaveProperty("freq");
    expect(payload).not.toHaveProperty("interval");
  });

  it("carries a quota's end condition when set", () => {
    expect(
      taskRepeatPayload(quota({ until: "2026-12-31", target_count: 2 })),
    ).toEqual({
      cadence: "quota",
      period: "week",
      target_count: 2,
      until: "2026-12-31",
    });
  });

  it("leaves the quota cadence when a frequency is chosen", () => {
    const daily = changeFrequency(quota(), "daily");

    expect(isQuotaRule(daily)).toBe(false);
    expect(daily).not.toHaveProperty("cadence");
    expect(taskRepeatPayload(daily)).toEqual({ freq: "daily", interval: 1 });
  });

  it("seeds the editor from a quota echo, keeping its cadence and target", () => {
    const read = {
      ...quota({ target_count: 4 }),
      start_date: "2026-10-26",
      end_date: null,
    };
    expect(recurrenceEditorInput(read)).toMatchObject({
      cadence: "quota",
      period: "week",
      target_count: 4,
    });
    expect(recurrenceEditorInput(read)).not.toHaveProperty("start_date");
  });

  it("compares quotas by target, not by a weekday mask", () => {
    expect(recurrenceEquals(quota(), quota())).toBe(true);
    expect(recurrenceEquals(quota(), quota({ target_count: 4 }))).toBe(false);
    expect(recurrenceEquals(quota(), rule())).toBe(false);
  });

  it("lands a fresh quota on Any N days this week · N left", () => {
    expect(quotaLandingLabel(3)).toBe("Any 3 days this week · 3 left");
    expect(quotaLandingLabel(1)).toBe("Any 1 day this week · 1 left");
  });

  it("prefers the server's repeat_label over the derived cadence label", () => {
    expect(repeatDisplayLabel(quota(), "3 times a week")).toBe(
      "3 times a week",
    );
    expect(repeatDisplayLabel(quota(), null)).toBe("3 times a week");
    expect(repeatDisplayLabel(null, null)).toBeNull();
  });
});

describe("monthly quota cadence", () => {
  it("labels and validates a monthly target against its own bound", () => {
    const monthly = quota({ period: "month", target_count: 8 });
    expect(cadenceLabel(monthly)).toBe("8 times a month");
    expect(validateRecurrence(monthly)).toBeNull();
    expect(validateRecurrence({ ...monthly, target_count: 32 })).toBe(
      "Pick between 1 and 31 times a month.",
    );
  });

  it("switches the period without losing a valid target and clamps week→7", () => {
    const monthly = withQuotaPeriod(quota({ target_count: 3 }), "month");
    expect(monthly.period).toBe("month");
    expect(monthly.target_count).toBe(3);
    const many = withQuotaTarget(monthly, 12);
    expect(many.target_count).toBe(12);

    const weekly = withQuotaPeriod(many, "week");
    expect(weekly.period).toBe("week");
    expect(weekly.target_count).toBe(7);
  });

  it("sends the month period on the wire", () => {
    const monthly = withQuotaPeriod(quota({ target_count: 3 }), "month");
    expect(taskRepeatPayload(monthly)).toEqual({
      cadence: "quota",
      period: "month",
      target_count: 3,
    });
  });

  it("words the landing line with the month", () => {
    expect(quotaLandingLabel(3, "month")).toBe(
      "Any 3 days this month · 3 left",
    );
  });
});
