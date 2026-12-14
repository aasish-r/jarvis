import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HealthCardChartView } from "../../components/health/HealthCardChart";
import type { HealthCardChart } from "../../types/healthPage";

const pt = (x: string, y: number | null) => ({
  x,
  y,
  row: null,
  col: null,
  highlight: false,
});

function weight(over: Partial<HealthCardChart> = {}): HealthCardChart {
  return {
    form: "line",
    range_label: "30 days",
    points: [
      pt("2026-12-01", 73),
      pt("2026-12-05", 72.4),
      pt("2026-12-09", 72.8),
      pt("2026-12-13", 72),
    ],
    target: 70,
    unit: "kg",
    ...over,
  };
}

describe("HealthCardChartView", () => {
  it("draws at its measured size, not stretched, with a date axis, a labelled target and a 7-day average (AC1)", () => {
    const { container } = render(
      <HealthCardChartView chart={weight()} title="Weight" />,
    );
    const svg = container.querySelector("svg") as SVGElement;
    expect(svg.getAttribute("preserveAspectRatio")).toBeNull();
    const width = Number(svg.getAttribute("width"));
    expect(svg.getAttribute("viewBox")).toBe(
      `0 0 ${width} ${svg.getAttribute("height")}`,
    );
    expect(screen.getByText("1 Dec")).toBeInTheDocument();
    expect(screen.getByText("13 Dec")).toBeInTheDocument();
    expect(screen.getByText("Target 70.0 kg")).toBeInTheDocument();
    expect(screen.getByTestId("chart-target")).toHaveAttribute(
      "stroke-dasharray",
    );
    expect(screen.getByTestId("chart-average")).toBeInTheDocument();
    expect(screen.getByTestId("chart-stats")).toHaveTextContent(
      "Low 72.0 kg · 13 Dec",
    );
    expect(screen.getByTestId("chart-stats")).toHaveTextContent(
      "High 73.0 kg · 1 Dec",
    );
    expect(screen.getByTestId("chart-stats")).toHaveTextContent(
      "Latest 72.0 kg · 13 Dec",
    );
  });

  it("reads one day with its unit under keyboard focus (AC2)", () => {
    render(<HealthCardChartView chart={weight()} title="Weight" />);
    const chart = screen.getByRole("group", { name: /Weight chart/ });
    chart.focus();
    fireEvent.keyDown(chart, { key: "Home" });
    expect(screen.getByTestId("chart-readout")).toHaveTextContent(
      "1 Dec: 73.0 kg",
    );
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(screen.getByTestId("chart-readout")).toHaveTextContent(
      "5 Dec: 72.4 kg",
    );
    fireEvent.keyDown(chart, { key: "End" });
    expect(screen.getByTestId("chart-readout")).toHaveTextContent(
      "13 Dec: 72.0 kg",
    );
  });

  it("skips days without a reading when stepping and says 'not logged' for a bar gap", () => {
    const bars = weight({
      form: "bars",
      target: null,
      unit: "kcal",
      points: [
        pt("2026-12-01", 1700),
        pt("2026-12-02", null),
        pt("2026-12-03", 1450),
      ],
    });
    render(<HealthCardChartView chart={bars} title="Food" />);
    const chart = screen.getByRole("group", { name: /Food chart/ });
    fireEvent.keyDown(chart, { key: "Home" });
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(screen.getByTestId("chart-readout")).toHaveTextContent(
      "2 Dec: not logged",
    );
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(screen.getByTestId("chart-readout")).toHaveTextContent(
      "3 Dec: 1,450 kcal",
    );
  });

  it("opens large on click and on Enter (AC3)", () => {
    const onOpen = vi.fn();
    render(
      <HealthCardChartView chart={weight()} title="Weight" onOpen={onOpen} />,
    );
    const chart = screen.getByRole("button", { name: /Weight chart/ });
    fireEvent.click(chart);
    fireEvent.keyDown(chart, { key: "Enter" });
    expect(onOpen).toHaveBeenCalledTimes(2);
  });

  it("plots a gap between weigh-ins by date, not by index", () => {
    const { container } = render(
      <HealthCardChartView
        chart={weight({
          target: null,
          points: [
            pt("2026-12-01", 70),
            pt("2026-12-02", 71),
            pt("2026-12-13", 72),
          ],
        })}
        title="Weight"
      />,
    );
    const xs = Array.from(container.querySelectorAll("circle")).map((c) =>
      Number(c.getAttribute("cx")),
    );
    // Day 1 -> 2 is one twelfth of the span; 2 -> 13 is eleven twelfths.
    expect((xs[1] - xs[0]) * 11).toBeCloseTo(xs[2] - xs[1], 0);
  });

  it("reads a heatmap cell with its weekday and minutes", () => {
    const points = Array.from({ length: 14 }, (_, i) => ({
      x: `2026-11-${String(i + 1).padStart(2, "0")}`,
      y: i === 3 ? 45 : 0,
      row: i % 7,
      col: Math.floor(i / 7),
      highlight: false,
    }));
    render(
      <HealthCardChartView
        chart={weight({ form: "heatmap", points, target: null, unit: "min" })}
        title="Steps"
      />,
    );
    fireEvent.pointerEnter(screen.getAllByTestId("heat-cell")[3]);
    expect(screen.getByTestId("chart-readout")).toHaveTextContent(
      "Wed 4 Nov: 45 min",
    );
  });

  describe("the picked day", () => {
    const fills = (container: HTMLElement, sel: string) =>
      Array.from(container.querySelectorAll(sel)).map(
        (e) => e.getAttribute("class") ?? "",
      );

    it("marks the line point whose x is the day in umber, the rest gold", () => {
      const { container } = render(
        <HealthCardChartView
          chart={weight()}
          title="Weight"
          day="2026-12-05"
        />,
      );
      const c = fills(container, "circle");
      expect(c.map((x) => x.includes("umber"))).toEqual([
        false,
        true,
        false,
        false,
      ]);
      expect(c[0]).toContain("fill-accent-gold");
    });

    it("marks today when no day is given", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-12-09T10:00:00"));
      const { container } = render(
        <HealthCardChartView chart={weight()} title="Weight" />,
      );
      vi.useRealTimers();
      expect(
        fills(container, "circle").map((x) => x.includes("umber")),
      ).toEqual([false, false, true, false]);
    });

    it("marks nothing when the range does not cover the day", () => {
      const { container } = render(
        <HealthCardChartView
          chart={weight()}
          title="Weight"
          day="2026-11-01"
        />,
      );
      expect(fills(container, "circle").some((x) => x.includes("umber"))).toBe(
        false,
      );
    });

    it("marks a heatmap cell, a daily bar and the week containing the day; never cycle lengths", () => {
      const mk = (form: HealthCardChart["form"], xs: string[]) => ({
        form,
        range_label: "r",
        points: xs.map((x, i) => ({ ...pt(x, 5), row: i % 7, col: 0 })),
        target: null,
        unit: null,
      });
      const heat = render(
        <HealthCardChartView
          chart={mk("heatmap", ["2026-12-01", "2026-12-02"])}
          title="H"
          day="2026-12-02"
        />,
      );
      expect(
        fills(heat.container, "rect[data-testid=heat-cell]").map((x) =>
          x.includes("umber"),
        ),
      ).toEqual([false, true]);
      heat.unmount();
      const weeks = render(
        <HealthCardChartView
          chart={mk("weekly_bars", ["2026-11-30", "2026-12-07"])}
          title="W"
          day="2026-12-09"
        />,
      );
      expect(
        fills(weeks.container, "rect").map((x) => x.includes("umber")),
      ).toEqual([false, true]);
      weeks.unmount();
      const cycles = render(
        <HealthCardChartView
          chart={mk("cycle_lengths", ["2026-11-02", "2026-12-01"])}
          title="C"
          day="2026-12-01"
        />,
      );
      expect(
        fills(cycles.container, "rect").some((x) => x.includes("umber")),
      ).toBe(false);
    });
  });
});
