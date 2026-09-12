import { useCallback, useEffect, useMemo, useRef, useState } from "react";

export type TimeSeriesXLayout = "point" | "band";

export interface UseTimeSeriesScaleOptions<T> {
  items: T[];
  width: number;
  height: number;
  padTop: number;
  padBottom: number;
  padLeft: number;
  padRight: number;
  /**
   * "point" spaces x positions evenly between the plot edges (line charts);
   * "band" centres each item in its own slot (bar charts).
   */
  xLayout: TimeSeriesXLayout;
}

/**
 * The shared time-series layout + interaction module. It owns:
 * - x positions and slot/bar widths for point or band layouts
 * - the linear y scale from a value domain to plot pixels
 * - the hovered index, outside-click/Escape dismissal, and the active item
 *
 * Charts supply their own value domain and tick values (via the helpers in
 * `charts/timeSeries`), then map their data and colors onto these coordinates.
 */
export function useTimeSeriesScale<T>({
  items,
  width,
  height,
  padTop,
  padBottom,
  padLeft,
  padRight,
  xLayout,
}: UseTimeSeriesScaleOptions<T>) {
  const [activeIdx, setActiveIdx] = useState<number | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (activeIdx === null) return;
    function onPointerDown(e: PointerEvent) {
      if (!wrapRef.current) return;
      if (!wrapRef.current.contains(e.target as Node)) setActiveIdx(null);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setActiveIdx(null);
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [activeIdx]);

  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const count = items.length;

  const xs = useMemo(() => {
    if (count === 0) return [];
    if (xLayout === "point") {
      if (count === 1) return [width / 2];
      return items.map((_, i) => padLeft + (i * plotW) / (count - 1));
    }
    return items.map(
      (_, i) => padLeft + plotW * ((i + 0.5) / Math.max(count, 1)),
    );
  }, [items, count, xLayout, width, padLeft, plotW]);

  const slotWidth = useMemo(() => {
    if (xLayout === "point") return count > 1 ? plotW / (count - 1) : width;
    return plotW / Math.max(count, 1);
  }, [xLayout, count, plotW, width]);

  const barW = xLayout === "band" && count > 0 ? (plotW / count) * 0.55 : 0;

  const scaleY = useCallback(
    (lo: number, hi: number) => {
      const range = hi - lo || 1;
      return (v: number) => padTop + plotH * (1 - (v - lo) / range);
    },
    [padTop, plotH],
  );

  const active =
    activeIdx !== null && activeIdx < count ? items[activeIdx] : null;

  return {
    activeIdx,
    setActiveIdx,
    active,
    wrapRef,
    xs,
    slotWidth,
    barW,
    plotW,
    plotH,
    scaleY,
  };
}
