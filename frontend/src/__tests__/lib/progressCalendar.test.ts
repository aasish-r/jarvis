import { describe, expect, it } from "vitest";
import { buildMonthGrid } from "../../lib/progressCalendar";

describe("buildMonthGrid", () => {
  it("builds a 6x7 month grid with leading blanks", () => {
    const grid = buildMonthGrid("2026-07-01");
    expect(grid).toHaveLength(42);
    expect(grid[0]).toBeNull();
  });
});

