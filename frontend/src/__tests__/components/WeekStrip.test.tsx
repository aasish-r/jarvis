import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WeekStrip } from "../../components/health/WeekStrip";

const week = (end: string, logged: string[] = []) =>
  Array.from({ length: 7 }, (_, i) => {
    const d = new Date(`${end}T12:00:00Z`);
    d.setUTCDate(d.getUTCDate() - (6 - i));
    const date = d.toISOString().slice(0, 10);
    return { date, logged: logged.includes(date) };
  });

describe("WeekStrip", () => {
  it("shows 7 pills, a dot only on logged days, and the picked day pressed (#581 AC1, AC4)", () => {
    render(
      <WeekStrip
        week={week("2026-12-14", ["2026-12-12"])}
        picked="2026-12-14"
        today="2026-12-14"
        onPick={vi.fn()}
      />,
    );
    expect(screen.getAllByRole("button", { pressed: false })).toHaveLength(6);
    expect(screen.getAllByRole("button", { pressed: true })).toHaveLength(1);
    expect(screen.getAllByTestId("day-dot")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Saturday, December 12, logged" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Today" }),
    ).not.toBeInTheDocument();
  });

  it("‹ picks the day 7 earlier; › is disabled while the strip ends today (AC3)", () => {
    const onPick = vi.fn();
    render(
      <WeekStrip
        week={week("2026-12-14")}
        picked="2026-12-12"
        today="2026-12-14"
        onPick={onPick}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Previous week" }));
    expect(onPick).toHaveBeenCalledWith("2026-12-05");
    expect(screen.getByRole("button", { name: "Next week" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Today" }));
    expect(onPick).toHaveBeenLastCalledWith("2026-12-14");
  });

  it("› picks min(day + 7, today) on an earlier strip", () => {
    const onPick = vi.fn();
    render(
      <WeekStrip
        week={week("2026-12-07")}
        picked="2026-12-05"
        today="2026-12-14"
        onPick={onPick}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Next week" }));
    expect(onPick).toHaveBeenCalledWith("2026-12-12");
  });

  it("› never goes past today", () => {
    const onPick = vi.fn();
    render(
      <WeekStrip
        week={week("2026-12-07")}
        picked="2026-12-09"
        today="2026-12-14"
        onPick={onPick}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Next week" }));
    expect(onPick).toHaveBeenCalledWith("2026-12-14");
  });
});
