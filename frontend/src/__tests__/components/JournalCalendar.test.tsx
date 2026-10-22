import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { JournalCalendar } from "../../components/JournalCalendar";

describe("JournalCalendar", () => {
  it("marks persisted weekly and monthly reflections only", () => {
    render(
      <JournalCalendar
        selectedDate="2026-08-02"
        weeklyDates={new Set(["2026-08-02"])}
        monthlyDates={new Set(["2026-08-01"])}
        onSelect={vi.fn()}
      />,
    );

    expect(
      screen.getByTestId("journal-calendar-date-2026-08-02"),
    ).toHaveAttribute("data-reflection", "weekly");
    expect(
      screen.getByTestId("journal-calendar-date-2026-08-01"),
    ).toHaveAttribute("data-reflection", "monthly");
    expect(
      screen.getByTestId("journal-calendar-date-2026-08-03"),
    ).not.toHaveAttribute("data-reflection");
  });

  it("navigates months and moves keyboard focus to a neighboring date", () => {
    render(
      <JournalCalendar
        selectedDate="2026-08-02"
        weeklyDates={new Set()}
        monthlyDates={new Set()}
        onSelect={vi.fn()}
      />,
    );

    const augustSecond = screen.getByTestId("journal-calendar-date-2026-08-02");
    augustSecond.focus();
    fireEvent.keyDown(augustSecond, { key: "ArrowRight" });
    expect(
      screen.getByTestId("journal-calendar-date-2026-08-03"),
    ).toHaveFocus();

    fireEvent.click(screen.getByRole("button", { name: "Next month" }));
    expect(
      screen.getByTestId("journal-calendar-date-2026-09-01"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(
      screen.getByTestId("journal-calendar-date-2026-08-01"),
    ).toBeInTheDocument();
  });

  it("follows an externally selected date into its month", () => {
    const { rerender } = render(
      <JournalCalendar
        selectedDate="2026-08-02"
        weeklyDates={new Set()}
        monthlyDates={new Set()}
        onSelect={vi.fn()}
      />,
    );

    rerender(
      <JournalCalendar
        selectedDate="2026-09-03"
        weeklyDates={new Set()}
        monthlyDates={new Set()}
        onSelect={vi.fn()}
      />,
    );

    expect(
      screen.getByTestId("journal-calendar-date-2026-09-03"),
    ).toHaveAttribute("aria-current", "date");
    expect(
      screen.queryByTestId("journal-calendar-date-2026-08-02"),
    ).not.toBeInTheDocument();
  });

  it("keeps and announces both persisted reflection markers on the same date", () => {
    render(
      <JournalCalendar
        selectedDate="2026-08-02"
        weeklyDates={new Set(["2026-08-02"])}
        monthlyDates={new Set(["2026-08-02"])}
        onSelect={vi.fn()}
      />,
    );

    expect(
      screen.getByTestId("journal-calendar-date-2026-08-02"),
    ).toHaveAttribute("data-reflection", "weekly monthly");
    expect(
      screen.getByTestId("journal-calendar-date-2026-08-02"),
    ).toHaveAccessibleName(/weekly and monthly reflections/i);
  });
});
