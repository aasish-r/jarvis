import { useState } from "react";
import { useKcalSeries } from "../hooks/useKcalSeries";
import { useTimeSeriesScale } from "../hooks/useTimeSeriesScale";
import { buildDietCaption } from "../lib/buildDietCaption";
import type { KcalWindow } from "../types/fitness";
import {
  ChartTooltip,
  HitTargets,
  WindowToggles,
  XAxisLabels,
  YAxisGrid,
  type AxisTick,
  type XAxisLabel,
} from "./charts/Chart";
import {
  dayTickLabel,
  formatTooltipDate,
  tickValuesFromZero,
  weeklyLabelStep,
} from "./charts/timeSeries";

const WINDOWS: KcalWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 220;
const PT = 24;
const PB = 36;
const PL = 44;
const PR = 8;

const TITLES: Record<KcalWindow, string> = {
  "7d": "Eaten vs target this week",
  "30d": "Eaten vs target last 30 days",
  "90d": "Eaten vs target last 90 days",
};

export function DietChart() {
  const [window, setWindow] = useState<KcalWindow>("7d");
  const { data } = useKcalSeries(window);
  const points = data?.points ?? [];
  const caption = buildDietCaption(points);

  const target = points.find((p) => p.target !== null)?.target ?? 0;
  const rawYMax = Math.max(target * 1.34, ...points.map((p) => p.kcal), 1);
  const { ticks, hi: yMax } = tickValuesFromZero(rawYMax, 4);

  const {
    activeIdx,
    setActiveIdx,
    active,
    wrapRef,
    xs,
    slotWidth,
    barW,
    scaleY,
  } = useTimeSeriesScale({
    items: points,
    width: W,
    height: H,
    padTop: PT,
    padBottom: PB,
    padLeft: PL,
    padRight: PR,
    xLayout: "band",
  });
  const yFor = scaleY(0, yMax);
  const targetY = yFor(target);

  const step = weeklyLabelStep(window);
  const xLabels: XAxisLabel[] = points.flatMap((p, i) => {
    if (i % step !== 0 && i !== points.length - 1) return [];
    return [{ key: p.date, x: xs[i], text: dayTickLabel(p.date, window) }];
  });
  const yTicks: AxisTick[] = ticks.map((t) => ({
    value: t,
    y: yFor(t),
    label: t === 0 ? "0" : `${Math.round(t / 100) * 100}`,
  }));

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">Diet</h2>
        <WindowToggles windows={WINDOWS} active={window} onChange={setWindow} />
      </header>

      <h3 className="font-serif text-2xl text-text-primary mb-1">
        {TITLES[window]}
      </h3>
      <p className="font-serif italic text-sm text-text-muted mb-3">
        {caption.empty ? (
          caption.text
        ) : (
          <>
            <span className="not-italic font-medium text-text-secondary">
              {caption.text}
            </span>
            {caption.aside && (
              <span className="text-text-dim"> {caption.aside}</span>
            )}
          </>
        )}
      </p>

      {!caption.empty && points.length > 0 && (
        <div ref={wrapRef} className="relative">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full h-52"
            preserveAspectRatio="none"
            role="img"
            aria-label={TITLES[window]}
          >
            <YAxisGrid
              testId="kcal-y-axis"
              ticks={yTicks}
              left={PL}
              right={W - PR}
            />

            {/* Bars */}
            <g data-testid="kcal-bars">
              {points.map((p, i) => {
                const missing = p.kcal === 0;
                const bh = missing
                  ? (H - PT - PB) * 0.1
                  : H - PB - yFor(p.kcal);
                const by = missing ? H - PB - bh : yFor(p.kcal);
                const isActive = activeIdx === i;
                return (
                  <g key={p.date}>
                    <rect
                      x={xs[i] - barW / 2}
                      y={by}
                      width={barW}
                      height={Math.max(2, bh)}
                      rx={2}
                      data-missing={missing ? "true" : "false"}
                      className={
                        missing
                          ? "fill-bg-chip stroke-border-default"
                          : isActive
                            ? "fill-text-primary"
                            : "fill-text-secondary"
                      }
                      strokeDasharray={missing ? "2 2" : undefined}
                    />
                  </g>
                );
              })}
            </g>

            <HitTargets
              xs={xs}
              keys={points.map((p) => p.date)}
              slotWidth={slotWidth}
              top={PT}
              height={H - PT - PB}
              onEnter={setActiveIdx}
              onLeave={() => setActiveIdx(null)}
              onClick={(i) => setActiveIdx((cur) => (cur === i ? null : i))}
            />

            {/* Target line */}
            {target > 0 && (
              <>
                <line
                  data-testid="kcal-target-line"
                  x1={PL}
                  x2={W - PR}
                  y1={targetY}
                  y2={targetY}
                  stroke="currentColor"
                  strokeDasharray="4 3"
                  strokeWidth={1.5}
                  className="text-accent-gold"
                />
                <text
                  x={PL + 4}
                  y={targetY - 4}
                  className="fill-accent-gold text-tiny font-medium"
                >
                  target · {Math.round(target).toLocaleString()}
                </text>
              </>
            )}

            <XAxisLabels
              testId="kcal-x-axis"
              labels={xLabels}
              y={H - PB + 14}
            />
          </svg>

          {active && activeIdx !== null && (
            <ChartTooltip
              testId="kcal-tooltip"
              leftPct={(xs[activeIdx] / W) * 100}
              topPct={(yFor(active.kcal === 0 ? 0 : active.kcal) / H) * 100}
            >
              <div className="font-medium text-text-primary">
                {formatTooltipDate(active.date)}
              </div>
              <div className="text-text-secondary">
                {active.kcal === 0
                  ? "No meals logged"
                  : `${Math.round(active.kcal).toLocaleString()} kcal`}
              </div>
              {active.target !== null && active.kcal > 0 && (
                <div className="text-text-dim">
                  {active.kcal <= active.target
                    ? `${Math.round(active.target - active.kcal).toLocaleString()} under target`
                    : `${Math.round(active.kcal - active.target).toLocaleString()} over target`}
                </div>
              )}
            </ChartTooltip>
          )}
        </div>
      )}
    </section>
  );
}
