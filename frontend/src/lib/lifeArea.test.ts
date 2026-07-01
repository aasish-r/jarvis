import { describe, expect, it } from "vitest";
import { lifeAreaLabel } from "./lifeArea";

describe("lifeAreaLabel", () => {
  it("formats work", () => {
    expect(lifeAreaLabel("work")).toBe("Work");
  });

  it("formats personal", () => {
    expect(lifeAreaLabel("personal")).toBe("Personal");
  });
});
