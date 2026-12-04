import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DayBars } from "../../../components/focus/DayBars";
import { niceMax } from "../../../components/focus/format";
import type { FocusWeekDay } from "../../../types/mental";

const day = (d: string, over: Partial<FocusWeekDay> = {}): FocusWeekDay => ({
  day: d,
  focused_min: 30,
  planned_min: 60,
  target_min: null,
  in_focus_opens: 0,
  in_focus_minutes: 0,
  outside_minutes: 0,
  outside_opens: 0,
  future: false,
  ...over,
});

describe("DayBars", () => {
  it("draws no bar for a future day and labels today", () => {
    render(
      <DayBars
        days={[
          day("2026-12-03"),
          day("2026-12-04"),
          day("2026-12-05", { future: true }),
        ]}
        today="2026-12-04"
        measure={(d) => d.focused_min}
        title={(d) => d.day}
        tone="gold"
        ariaLabel="x"
        testId="c"
      />,
    );
    expect(screen.getByText("Today")).toBeVisible();
    expect(
      screen
        .getByTestId("c-2026-12-03")
        .querySelectorAll("rect.fill-accent-gold"),
    ).toHaveLength(1);
    expect(
      screen
        .getByTestId("c-2026-12-05")
        .querySelectorAll("rect.fill-accent-gold"),
    ).toHaveLength(0);
  });

  it("uses the dark red accent for distraction marks", () => {
    const { container } = render(
      <DayBars
        days={[day("2026-12-03", { in_focus_opens: 3 })]}
        today="2026-12-04"
        measure={(d) => d.in_focus_opens}
        title={(d) => d.day}
        tone="red"
        ariaLabel="x"
        testId="c"
      />,
    );
    expect(container.querySelector("rect.fill-accent-red-dark")).not.toBeNull();
  });

  it("labels an empty week's axis with two distinct whole numbers", () => {
    const { container } = render(
      <DayBars
        days={[day("2026-12-03"), day("2026-12-04")]}
        today="2026-12-04"
        measure={(d) => d.in_focus_opens}
        title={(d) => d.day}
        tone="red"
        ariaLabel="x"
        testId="c"
      />,
    );
    const labels = [...container.querySelectorAll("text.tabular-nums")].map(
      (t) => t.textContent,
    );
    expect(labels).toEqual(["1", "2"]);
  });

  it("keeps every axis top even, so the midline is a whole number", () => {
    for (const value of [0, 1, 3, 5, 7, 13, 15, 25, 45, 95, 105, 130, 999]) {
      const top = niceMax(value);
      expect(top).toBeGreaterThanOrEqual(value);
      expect(Number.isInteger(top / 2)).toBe(true);
    }
    expect(niceMax(45)).toBe(50);
    expect(niceMax(130)).toBe(150);
  });
});
