import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TimeGrid } from "../../components/TimeGrid";

vi.mock("../../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({ tasks: [], loading: false, error: null }),
}));

function renderTodayGrid() {
  return render(
    <TimeGrid
      scheduledBlocks={[]}
      gcalEvents={[]}
      selectedDate="2026-05-28"
    />,
  );
}

function nowLine(container: HTMLElement) {
  return container.querySelector(".pointer-events-none.z-20");
}

describe("TimeGrid live time", () => {
  const scrollTo = vi.fn();

  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-05-28T10:00:00"));
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      value: vi.fn().mockReturnValue({ matches: false }),
    });
    Object.defineProperty(HTMLDivElement.prototype, "scrollTo", {
      configurable: true,
      value: scrollTo,
    });
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("moves the now-line after a clock tick", () => {
    const { container } = renderTodayGrid();

    expect(nowLine(container)).toHaveStyle({ top: "960px" });

    act(() => vi.advanceTimersByTime(60_000));

    expect(nowLine(container)).toHaveStyle({ top: "961.6px" });
  });

  it("updates the now-line immediately when the tab becomes visible", () => {
    const { container } = renderTodayGrid();

    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
      vi.setSystemTime(new Date("2026-05-28T11:30:00"));
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "visible",
      });
      document.dispatchEvent(new Event("visibilitychange"));
    });

    expect(nowLine(container)).toHaveStyle({ top: "1104px" });
  });

  it("recenters at the current time when the window regains focus", () => {
    renderTodayGrid();
    scrollTo.mockClear();
    vi.setSystemTime(new Date("2026-05-28T11:30:00"));

    act(() => window.dispatchEvent(new Event("focus")));

    expect(scrollTo).toHaveBeenCalledWith({
      top: 1024,
      behavior: "smooth",
    });
  });

  it("removes the now-line after midnight for a formerly-today grid", () => {
    const { container } = renderTodayGrid();

    vi.setSystemTime(new Date("2026-05-29T00:00:00"));
    act(() => vi.advanceTimersByTime(60_000));

    expect(nowLine(container)).toBeNull();
  });
});
