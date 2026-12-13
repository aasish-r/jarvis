import { describe, expect, it } from "vitest";
import { formatTick } from "../../lib/healthChart";

describe("formatTick", () => {
  it("keeps a half-kilo step distinct on a narrow weight range", () => {
    const labels = [81, 81.5, 82, 82.5, 83].map((t) => formatTick(t, "kg"));
    expect(labels).toEqual(["81", "81.5", "82", "82.5", "83"]);
    expect(new Set(labels).size).toBe(labels.length);
  });

  it("writes hours with an h and kcal as whole numbers", () => {
    expect(formatTick(7.5, "h")).toBe("7.5h");
    expect(formatTick(1850, "kcal")).toBe("1,850");
  });
});
