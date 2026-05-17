import { describe, expect, it } from "vitest";
import { formatAmount, parseAmount } from "../../lib/amount";

describe("parseAmount", () => {
  it.each([
    ["200g", { qty: 200, unit: "g" }],
    ["1.5 cup", { qty: 1.5, unit: "cup" }],
    ["2", { qty: 2, unit: "piece" }],
    ["200", { qty: 200, unit: "g" }],
    ["1/2 cup", { qty: 0.5, unit: "cup" }],
    ["1 tbsp", { qty: 1, unit: "tbsp" }],
    ["200 grams", { qty: 200, unit: "g" }],
    ["200g paneer", { qty: 200, unit: "g" }],
  ])("parses %s", (input, expected) => {
    expect(parseAmount(input)).toEqual(expected);
  });

  it.each([["a handful"], [""], ["   "]])(
    "returns null for invalid input %s",
    (input) => {
      expect(parseAmount(input)).toBeNull();
    },
  );

  it("aliases tablespoon to tbsp", () => {
    expect(parseAmount("2 tablespoon")).toEqual({ qty: 2, unit: "tbsp" });
  });
  it("aliases teaspoon to tsp", () => {
    expect(parseAmount("3 teaspoons")).toEqual({ qty: 3, unit: "tsp" });
  });
  it("aliases ml/milliliter", () => {
    expect(parseAmount("250 milliliter")).toEqual({ qty: 250, unit: "ml" });
  });
  it("aliases pieces/pc", () => {
    expect(parseAmount("4 pieces")).toEqual({ qty: 4, unit: "piece" });
    expect(parseAmount("4 pc")).toEqual({ qty: 4, unit: "piece" });
  });
  it("treats bare 10 as piece (boundary inclusive)", () => {
    expect(parseAmount("10")).toEqual({ qty: 10, unit: "piece" });
  });
  it("treats bare 11 as g", () => {
    expect(parseAmount("11")).toEqual({ qty: 11, unit: "g" });
  });
});

describe("formatAmount", () => {
  it.each([
    [200, "g", "200g"],
    [1, "tbsp", "1 tbsp"],
    [2, "piece", "2 pieces"],
    [0.5, "cup", "0.5 cup"],
    [1, "piece", "1 piece"],
    [250, "ml", "250ml"],
  ])("formats (%s, %s)", (qty, unit, expected) => {
    expect(formatAmount(qty, unit)).toBe(expected);
  });
});
