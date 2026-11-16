import { describe, expect, it } from "vitest";
import { formatDateSpan, formatTripLabel } from "./money";

describe("trip tags (#361)", () => {
  it("reads a trip tag as city, trip and date span", () => {
    expect(formatTripLabel("vizag-trip", "2026-11-11", "2026-11-15")).toBe(
      "Vizag trip · 11–15 Nov",
    );
  });

  it("drops the month disambiguator and title-cases a multi-word city", () => {
    expect(
      formatTripLabel("vizag-trip-nov-2026", "2026-11-11", "2026-11-15"),
    ).toBe("Vizag trip · 11–15 Nov");
    expect(
      formatTripLabel("navi-mumbai-trip", "2026-11-01", "2026-11-02"),
    ).toBe("Navi Mumbai trip · 1–2 Nov");
  });

  it("leaves ordinary tags alone", () => {
    expect(formatTripLabel("car", "2026-11-01", "2026-11-02")).toBeNull();
    expect(formatTripLabel("tripwire", "2026-11-01", "2026-11-02")).toBeNull();
  });

  it("spans months and single days", () => {
    expect(formatDateSpan("2026-11-30", "2026-12-02")).toBe("30 Nov – 2 Dec");
    expect(formatDateSpan("2026-11-03", "2026-11-03")).toBe("3 Nov");
  });
});
