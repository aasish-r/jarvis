import { describe, expect, it } from "vitest";
import {
  formatFeedDay,
  formatInr,
  formatMonthLabel,
  formatMonthLong,
  formatShortDate,
  minorToRupeeInput,
  normaliseTag,
  parseRupeeInput,
  parseTagInput,
  shiftMonth,
  transactionTitle,
  windowLabel,
} from "../../lib/money";

describe("month helpers", () => {
  it("steps across a year boundary", () => {
    expect(shiftMonth("2026-11", -1)).toBe("2026-10");
    expect(shiftMonth("2026-01", -1)).toBe("2025-12");
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
  });

  it("names the month in full", () => {
    expect(formatMonthLong("2026-11")).toBe("November 2026");
  });

  it("labels feed days relative to today", () => {
    expect(formatFeedDay("2026-11-16", "2026-11-16")).toBe("Today");
    expect(formatFeedDay("2026-11-15", "2026-11-16")).toBe("Yesterday");
    expect(formatFeedDay("2026-11-14", "2026-11-16")).toBe("Sat, 14 Nov");
    expect(formatFeedDay("2026-10-31", "2026-11-01")).toBe("Yesterday");
  });
});

describe("transactionTitle", () => {
  it("falls back from title to merchant to Unnamed", () => {
    expect(transactionTitle({ title: "Fuel at HP", merchant: "HP" })).toBe(
      "Fuel at HP",
    );
    expect(transactionTitle({ title: null, merchant: "HP" })).toBe("HP");
    expect(transactionTitle({ title: " ", merchant: null })).toBe("Unnamed");
  });
});

describe("tags", () => {
  it("normalises to lower-kebab", () => {
    expect(normaliseTag(" Vizag Trip ")).toBe("vizag-trip");
    expect(normaliseTag("#car")).toBe("car");
    expect(normaliseTag("a".repeat(50))).toHaveLength(40);
  });

  it("parses a typed list into unique tags", () => {
    expect(parseTagInput("car, Car, vizag trip,, ")).toEqual([
      "car",
      "vizag-trip",
    ]);
  });
});

describe("formatInr", () => {
  it("groups rupees the Indian way", () => {
    expect(formatInr(0)).toBe("₹0");
    expect(formatInr(100)).toBe("₹1");
    expect(formatInr(12956100)).toBe("₹1,29,561");
    expect(formatInr(123456700)).toBe("₹12,34,567");
  });

  it("shows paise only when they exist", () => {
    expect(formatInr(19950)).toBe("₹199.50");
    expect(formatInr(123456789)).toBe("₹12,34,567.89");
  });

  it("renders a negative number honestly", () => {
    expect(formatInr(-7000000)).toBe("−₹70,000");
  });
});

describe("parseRupeeInput", () => {
  it("parses whole and paise amounts", () => {
    expect(parseRupeeInput("2400")).toBe(240000);
    expect(parseRupeeInput("2,400")).toBe(240000);
    expect(parseRupeeInput("₹1,29,561")).toBe(12956100);
    expect(parseRupeeInput("199.5")).toBe(19950);
    expect(parseRupeeInput("199.50")).toBe(19950);
  });

  it("rejects invalid input instead of guessing", () => {
    expect(parseRupeeInput("")).toBeNull();
    expect(parseRupeeInput("abc")).toBeNull();
    expect(parseRupeeInput("-5")).toBeNull();
    expect(parseRupeeInput("1.234")).toBeNull();
  });
});

describe("minorToRupeeInput", () => {
  it("round-trips through the form input", () => {
    expect(minorToRupeeInput(200000)).toBe("2000");
    expect(minorToRupeeInput(200050)).toBe("2000.50");
  });
});

describe("date labels", () => {
  it("labels the payday window and a month bucket", () => {
    expect(windowLabel({ start: "2026-10-30", end: "2026-11-29" })).toBe(
      "until 29 Nov",
    );
    expect(formatShortDate("2026-11-29")).toBe("29 Nov");
    expect(formatShortDate(null)).toBe("—");
    expect(formatMonthLabel("2026-10")).toBe("Oct");
    expect(formatMonthLabel("2027-01")).toBe("Jan 27");
  });
});
