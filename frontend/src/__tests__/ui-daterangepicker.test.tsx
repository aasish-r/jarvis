import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DateRangePicker, type DateRange } from "../ui";

const EMPTY: DateRange = { after: null, before: null };

describe("DateRangePicker", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-09-15T12:00:00"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  function open() {
    fireEvent.click(screen.getByRole("button", { name: "Due" }));
  }

  function day(iso: string) {
    return screen.getByRole("button", { name: iso });
  }

  it("selects a two-day range as a half-open window", () => {
    const onChange = vi.fn();
    render(<DateRangePicker value={EMPTY} onChange={onChange} label="Due" />);

    open();
    fireEvent.click(day("2026-09-21"));
    fireEvent.click(day("2026-09-27"));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(onChange).toHaveBeenCalledWith({
      after: "2026-09-21",
      before: "2026-09-28",
    });
  });

  it("treats a single day as [D, D+1)", () => {
    const onChange = vi.fn();
    render(<DateRangePicker value={EMPTY} onChange={onChange} label="Due" />);

    open();
    fireEvent.click(day("2026-09-21"));
    fireEvent.click(day("2026-09-21"));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(onChange).toHaveBeenCalledWith({
      after: "2026-09-21",
      before: "2026-09-22",
    });
  });

  it("sets the range directly from a preset", () => {
    const onChange = vi.fn();
    render(
      <DateRangePicker
        value={EMPTY}
        onChange={onChange}
        label="Due"
        presets={[
          {
            id: "this-week",
            label: "This week",
            after: "2026-09-21",
            before: "2026-09-28",
          },
        ]}
      />,
    );

    open();
    fireEvent.click(screen.getByRole("button", { name: "This week" }));

    expect(onChange).toHaveBeenCalledWith({
      after: "2026-09-21",
      before: "2026-09-28",
    });
  });

  it("clears the range and notifies onClear", () => {
    const onChange = vi.fn();
    const onClear = vi.fn();
    render(
      <DateRangePicker
        value={{ after: "2026-09-21", before: "2026-09-28" }}
        onChange={onChange}
        onClear={onClear}
        label="Due"
      />,
    );

    open();
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));

    expect(onChange).toHaveBeenCalledWith({ after: null, before: null });
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("shows the chosen span on the trigger", () => {
    render(
      <DateRangePicker
        value={{ after: "2026-09-21", before: "2026-09-28" }}
        onChange={vi.fn()}
        label="Due"
      />,
    );

    expect(screen.getByRole("button", { name: "Due" })).toHaveTextContent(
      "Sep 21 – Sep 27",
    );
  });

  it("navigates between months", () => {
    render(<DateRangePicker value={EMPTY} onChange={vi.fn()} label="Due" />);

    open();
    expect(screen.getByText("September 2026")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(screen.getByText("August 2026")).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    render(<DateRangePicker value={EMPTY} onChange={vi.fn()} label="Due" />);

    open();
    expect(day("2026-09-21")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(
      screen.queryByRole("button", { name: "2026-09-21" }),
    ).not.toBeInTheDocument();
  });
});
