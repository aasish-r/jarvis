import { describe, expect, it } from "vitest";
import {
  formatInr,
  formatMonthLabel,
  formatShortDate,
  minorToRupeeInput,
  parseRupeeInput,
  windowLabel,
} from "../../lib/money";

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
