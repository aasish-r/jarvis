import { describe, expect, it } from "vitest";
import {
  repeatRuleFromParsedData,
  suggestionRepeatLabel,
} from "../../lib/suggestions";

describe("suggestionRepeatLabel", () => {
  it("prefers the server's own label", () => {
    expect(
      suggestionRepeatLabel({
        repeat_label: "Every Monday",
        repeat: { freq: "daily" },
      }),
    ).toBe("Every Monday");
  });

  it("derives 'Every day' from a chat-written rule with no interval", () => {
    expect(suggestionRepeatLabel({ repeat: { freq: "daily" } })).toBe(
      "Every day",
    );
  });

  it("derives a weekday label from a weekly rule with no interval", () => {
    expect(
      suggestionRepeatLabel({ repeat: { freq: "weekly", weekdays: [0] } }),
    ).toBe("Mon");
  });

  it("derives the quota wording", () => {
    expect(
      suggestionRepeatLabel({
        repeat: { cadence: "quota", period: "week", target_count: 3 },
      }),
    ).toBe("3 times a week");
  });

  it("falls back to the default quota target when none was written", () => {
    expect(
      suggestionRepeatLabel({
        repeat: { cadence: "quota", period: "week" },
      }),
    ).toBe("3 times a week");
  });

  it("returns null for an absent or malformed rule", () => {
    expect(suggestionRepeatLabel({})).toBeNull();
    expect(suggestionRepeatLabel({ repeat: "daily" })).toBeNull();
    expect(
      suggestionRepeatLabel({ repeat: { freq: "fortnightly" } }),
    ).toBeNull();
  });
});

describe("repeatRuleFromParsedData", () => {
  it("fills the defaults a model-written rule can omit", () => {
    expect(repeatRuleFromParsedData({ repeat: { freq: "daily" } })).toEqual({
      freq: "daily",
      interval: 1,
      weekdays: [],
      month_day: null,
      until: null,
      count: null,
    });
  });

  it("normalizes a weekly rule's weekday list", () => {
    expect(
      repeatRuleFromParsedData({
        repeat: { freq: "weekly", interval: 2, weekdays: [4, 0, 4] },
      }),
    ).toMatchObject({
      freq: "weekly",
      interval: 2,
      weekdays: [0, 4],
    });
  });

  it("normalizes a quota rule", () => {
    expect(
      repeatRuleFromParsedData({
        repeat: { cadence: "quota", period: "month", target_count: 5 },
      }),
    ).toMatchObject({
      cadence: "quota",
      period: "month",
      target_count: 5,
      interval: 1,
      weekdays: [],
      month_day: null,
    });
  });

  it("rejects a rule with no usable frequency", () => {
    expect(repeatRuleFromParsedData({})).toBeNull();
    expect(repeatRuleFromParsedData({ repeat: null })).toBeNull();
    expect(repeatRuleFromParsedData({ repeat: { freq: "hourly" } })).toBeNull();
  });
});
