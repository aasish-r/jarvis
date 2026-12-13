import { describe, expect, it } from "vitest";
import {
  addToScreens,
  isAddableView,
  removeFromScreens,
  SCREEN_CAPACITY,
} from "../../lib/surfaces";

const view = (id: string) => ({ view_id: id, props: {} });

describe("surfaces", () => {
  it("only self-fetching views are addable", () => {
    expect(isAddableView("fitness.weight_trend")).toBe(true);
    expect(isAddableView("planner.dayCalendar")).toBe(true);
    expect(isAddableView("tasks.whiteboard")).toBe(true);
    expect(isAddableView("tasks.list")).toBe(false);
    expect(isAddableView("goals.list")).toBe(false);
  });

  it("opens the first screen when there are none", () => {
    expect(addToScreens([], view("a"))).toEqual({
      screens: [[view("a")]],
      screenIndex: 0,
    });
  });

  it("fills a screen up to its capacity, then opens the next", () => {
    let screens: ReturnType<typeof addToScreens>["screens"] = [];
    let last = -1;
    for (let i = 0; i < SCREEN_CAPACITY + 1; i += 1) {
      const result = addToScreens(screens, view(`v${i}`));
      screens = result.screens;
      last = result.screenIndex;
    }
    expect(screens).toHaveLength(2);
    expect(screens[0]).toHaveLength(SCREEN_CAPACITY);
    expect(last).toBe(1);
  });

  it("puts a view on the next earlier screen that has room", () => {
    const result = addToScreens(
      [[view("a"), view("b")], [view("c")]],
      view("d"),
    );
    expect(result.screenIndex).toBe(1);
  });

  it("does not add the same view twice", () => {
    const screens = [[view("a")]];
    expect(addToScreens(screens, view("a"))).toEqual({
      screens,
      screenIndex: 0,
    });
  });

  it("drops a screen that becomes empty", () => {
    expect(removeFromScreens([[view("a")], [view("b")]], "a")).toEqual([
      [view("b")],
    ]);
  });
});
