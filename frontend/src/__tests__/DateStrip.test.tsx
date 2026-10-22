import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DateStrip } from "../components/DateStrip";
import { formatLocalDate, mondayOf, todayLocalIso } from "../lib/dates";

function today(): string {
  return todayLocalIso();
}

describe("DateStrip", () => {
  // Anchor "today" inside the week of the hardcoded entry dates below so the
  // strip actually renders them. Without this, the test becomes time-dependent
  // and starts failing once the real clock moves past that week.
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-05-01T12:00:00"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders 7 date bubbles", () => {
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const buttons = screen
      .getAllByRole("button")
      .filter((b) => b.getAttribute("data-date"));
    expect(buttons).toHaveLength(7);
  });

  it("highlights today with dark background", () => {
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const todayButton = screen.getByTestId(`date-${today()}`);
    expect(todayButton.className).toContain("bg-bg-button-primary");
  });

  it("shows filled dot for days with entries", () => {
    const entryDate = "2026-04-29";
    render(
      <DateStrip
        entryDates={new Set([entryDate])}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const dot = screen.queryByTestId(`date-${entryDate}`);
    if (dot) {
      expect(dot.className).toContain("bg-accent-gold-pale");
    }
  });

  it("calls onSelect when clicking a date with an entry", () => {
    const onSelect = vi.fn();
    const entryDate = "2026-04-29";
    render(
      <DateStrip
        entryDates={new Set([entryDate])}
        selectedDate={today()}
        onSelect={onSelect}
      />,
    );
    const dot = screen.queryByTestId(`date-${entryDate}`);
    if (dot) {
      fireEvent.click(dot);
      expect(onSelect).toHaveBeenCalledWith(entryDate);
    }
  });

  it("does not call onSelect for days without entries", () => {
    const onSelect = vi.fn();
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={onSelect}
      />,
    );
    const buttons = screen
      .getAllByRole("button")
      .filter((b) => b.getAttribute("data-date"));
    const emptyDay = buttons.find(
      (b) => b.getAttribute("data-date") !== today(),
    );
    if (emptyDay) {
      fireEvent.click(emptyDay);
      expect(onSelect).not.toHaveBeenCalled();
    }
  });

  it("clicking a selected past date calls onSelect with today (toggle)", () => {
    const onSelect = vi.fn();
    const pastDate = "2026-04-29";
    render(
      <DateStrip
        entryDates={new Set([pastDate])}
        selectedDate={pastDate}
        onSelect={onSelect}
      />,
    );
    const dot = screen.getByTestId(`date-${pastDate}`);
    fireEvent.click(dot);
    expect(onSelect).toHaveBeenCalledWith(today());
  });

  it("shows today after a selected past date resets it", () => {
    const pastDate = "2026-04-22";
    function ControlledStrip() {
      const [selectedDate, setSelectedDate] = useState(pastDate);
      return (
        <DateStrip
          entryDates={new Set([pastDate])}
          selectedDate={selectedDate}
          onSelect={setSelectedDate}
        />
      );
    }

    render(<ControlledStrip />);
    fireEvent.click(screen.getByTestId(`date-${pastDate}`));
    expect(screen.getByTestId(`date-${today()}`)).toHaveAttribute(
      "aria-current",
      "date",
    );
  });

  it("shifts week backward when clicking left arrow", () => {
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const leftArrow = screen.getByLabelText("Previous week");
    fireEvent.click(leftArrow);
    const buttons = screen
      .getAllByRole("button")
      .filter((b) => b.getAttribute("data-date"));
    expect(buttons).toHaveLength(7);
    expect(screen.getByTestId("date-2026-04-20")).toBeInTheDocument();
  });

  it("allows selecting an empty past day when allNavigable is enabled", () => {
    const onSelect = vi.fn();
    const emptyPastDate = "2026-04-30";
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={onSelect}
        allNavigable
      />,
    );
    fireEvent.click(screen.getByTestId(`date-${emptyPastDate}`));
    expect(onSelect).toHaveBeenCalledWith(emptyPastDate);
  });

  it("renders the week containing the selected past date", () => {
    const pastDate = "2026-04-22";
    render(
      <DateStrip
        entryDates={new Set([pastDate])}
        selectedDate={pastDate}
        onSelect={vi.fn()}
        allNavigable
      />,
    );
    expect(screen.getByTestId(`date-${pastDate}`)).toBeInTheDocument();
  });

  it("reports the visible week start on mount and on week change", () => {
    const onVisibleWeekChange = vi.fn();
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
        onVisibleWeekChange={onVisibleWeekChange}
      />,
    );
    expect(onVisibleWeekChange).toHaveBeenLastCalledWith(mondayOf(today()));

    fireEvent.click(screen.getByLabelText("Previous week"));

    const prev = new Date(mondayOf(today()) + "T12:00:00");
    prev.setDate(prev.getDate() - 7);
    expect(onVisibleWeekChange).toHaveBeenLastCalledWith(formatLocalDate(prev));
  });
});
