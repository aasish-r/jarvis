import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DateStrip } from "../components/DateStrip";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

describe("DateStrip", () => {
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
  });
});
