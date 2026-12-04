import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DayBars } from "../../../components/focus/DayBars";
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
});
