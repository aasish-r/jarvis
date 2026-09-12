import { useState } from "react";
import { useDeficitSeries } from "../hooks/useDeficitSeries";
import { useTimeSeriesScale } from "../hooks/useTimeSeriesScale";
import { buildDeficitSummary } from "../lib/buildDeficitSummary";
import type { DeficitPoint, DeficitWindow } from "../types/fitness";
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

const WINDOWS: DeficitWindow[] = ["7d", "30d", "90d"];
const W = 520;
const H = 260;
const PT = 16;
const PB = 36;
const PL = 44;
const PR = 8;

const TITLES: Record<DeficitWindow, string> = {
  "7d": "Deficit this week",
  "30d": "Deficit last 30 days",
  "90d": "Deficit last 90 days",
};

const MIN_BELOW = 200;

function tooltipBody(p: DeficitPoint): {
  total: number;
  signed: string;
  diet: number;
  workouts: number;
} {
  const dietNet = p.diet_savings - p.diet_surplus;
  const total = dietNet + p.workout_burn;
  const signed =
    total === 0
      ? "Even"
      : total > 0
        ? `${Math.round(total).toLocaleString()} kcal saved`
        : `${Math.round(-total).toLocaleString()} kcal over`;
  return { total, signed, diet: dietNet, workouts: p.workout_burn };
}

export function DeficitChart() {
  const [window, setWindow] = useState<DeficitWindow>("7d");
  const { data } = useDeficitSeries(window);
  const points = data?.points ?? [];
  const summary = data?.summary ?? {
    total_kcal: 0,
    fat_kg: null,
    from_diet: 0,
    from_workouts: 0,
  };
  const display = buildDeficitSummary(summary);

  const rawYMaxAbove = Math.max(
    1,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_savings + p.workout_burn),
    ),
  );
  const rawYMaxBelow = Math.max(
    MIN_BELOW,
    ...points.map((p) =>
      p.is_empty_day ? 0 : Math.max(0, p.diet_surplus - p.workout_burn),
    ),
  );
  const ticksAbove = tickValuesFromZero(rawYMaxAbove, 3);
  const ticksBelow = tickValuesFromZero(rawYMaxBelow, 2);
  const yMaxAbove = ticksAbove.hi;
  const yMaxBelow = ticksBelow.hi;

  const totalScale = yMaxAbove + yMaxBelow;

  const {
    activeIdx,
    setActiveIdx,
    active,
    wrapRef,
    xs,
    slotWidth,
    barW,
    plotH,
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

  const zeroY = PT + plotH * (yMaxAbove / totalScale);
  const yForAbove = (v: number) =>
    zeroY - (v / yMaxAbove) * (plotH * (yMaxAbove / totalScale));
  const yForBelow = (v: number) =>
    zeroY + (v / yMaxBelow) * (plotH * (yMaxBelow / totalScale));

  const step = weeklyLabelStep(window);
  const xLabels: XAxisLabel[] = points.flatMap((p, i) => {
    if (i % step !== 0 && i !== points.length - 1) return [];
    return [{ key: p.date, x: xs[i], text: dayTickLabel(p.date, window) }];
  });

  const yTicks: AxisTick[] = [
    ...ticksAbove.ticks.map((t) => ({
      key: `a-${t}`,
      value: t,
      y: yForAbove(t),
      label: t === 0 ? "0" : `+${Math.round(t).toLocaleString()}`,
    })),
    ...ticksBelow.ticks.slice(1).map((t) => ({
      key: `b-${t}`,
      value: t,
      y: yForBelow(t),
      label: `−${Math.round(t).toLocaleString()}`,
    })),
  ];

  return (
    <section className="mb-6">
      <header className="flex justify-between items-baseline mb-2">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          Deficit
        </h2>
        <WindowToggles windows={WINDOWS} active={window} onChange={setWindow} />
      </header>

      <h3 className="font-serif text-2xl text-text-primary mb-1">
        {TITLES[window]}
      </h3>

      {display.empty ? (
        <p className="font-serif italic text-sm text-text-muted py-6">
          Your deficit shows up here once you start logging meals or activity.
        </p>
      ) : (
        <>
          <div className="flex items-baseline gap-3 mb-2">
            <span className="font-serif text-4xl font-semibold text-text-primary">
              {display.hero}
            </span>
            <span className="font-serif italic text-sm text-text-muted">
              {display.subtitle}
            </span>
          </div>
          <div className="flex gap-5 text-xs text-text-muted mb-3">
            <span className="flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 bg-text-secondary rounded-sm" />
              {display.fromDiet}
            </span>
            <span className="flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 bg-accent-gold rounded-sm" />
              {display.fromWorkouts}
            </span>
          </div>

          <div ref={wrapRef} className="relative">
            <svg
              viewBox={`0 0 ${W} ${H}`}
              className="w-full h-64"
              preserveAspectRatio="none"
              role="img"
              aria-label={TITLES[window]}
            >
              <YAxisGrid
                testId="deficit-y-axis"
                ticks={yTicks}
                left={PL}
                right={W - PR}
              />

              <g data-testid="deficit-savings-bars">
                {points.map((p, i) => {
                  if (p.is_empty_day || p.diet_savings <= 0) return null;
                  const h = zeroY - yForAbove(p.diet_savings);
                  return (
                    <rect
                      key={p.date}
                      x={xs[i] - barW / 2}
                      y={zeroY - h}
                      width={barW}
                      height={Math.max(1, h)}
                      rx={2}
                      className={
                        activeIdx === i
                          ? "fill-text-primary"
                          : "fill-text-secondary"
                      }
                    />
                  );
                })}
              </g>
              <g data-testid="deficit-workout-bars">
                {points.map((p, i) => {
                  if (p.is_empty_day) return null;
                  const effective = Math.max(
                    0,
                    p.workout_burn - p.diet_surplus,
                  );
                  if (effective <= 0) return null;
                  const baseTop = zeroY - (zeroY - yForAbove(p.diet_savings));
                  const h =
                    (effective / yMaxAbove) *
                    (plotH * (yMaxAbove / totalScale));
                  return (
                    <rect
                      key={p.date}
                      x={xs[i] - barW / 2}
                      y={baseTop - h}
                      width={barW}
                      height={Math.max(1, h)}
                      rx={2}
                      className={
                        activeIdx === i
                          ? "fill-accent-gold-soft"
                          : "fill-accent-gold"
                      }
                    />
                  );
                })}
              </g>

              <g data-testid="deficit-surplus-bars">
                {points.map((p, i) => {
                  if (p.is_empty_day) return null;
                  const surplusOver = Math.max(
                    0,
                    p.diet_surplus - p.workout_burn,
                  );
                  if (surplusOver <= 0) return null;
                  const h = yForBelow(surplusOver) - zeroY;
                  return (
                    <rect
                      key={p.date}
                      data-surplus="true"
                      x={xs[i] - barW / 2}
                      y={zeroY}
                      width={barW}
                      height={Math.max(1, h)}
                      rx={2}
                      className={
                        activeIdx === i
                          ? "fill-accent-red"
                          : "fill-accent-red opacity-85"
                      }
                    />
                  );
                })}
              </g>

              <g>
                {points.map((p, i) => {
                  if (!p.is_empty_day) return null;
                  return (
                    <rect
                      key={p.date}
                      x={xs[i] - barW / 2}
                      y={zeroY - 8}
                      width={barW}
                      height={16}
                      rx={2}
                      className="fill-bg-chip stroke-border-default"
                      strokeDasharray="2 2"
                    />
                  );
                })}
              </g>

              <line
                data-testid="deficit-zero-line"
                x1={PL}
                x2={W - PR}
                y1={zeroY}
                y2={zeroY}
                stroke="currentColor"
                strokeWidth={1}
                className="text-text-secondary"
              />

              <HitTargets
                xs={xs}
                keys={points.map((p) => p.date)}
                slotWidth={slotWidth}
                top={PT}
                height={plotH}
                onEnter={setActiveIdx}
                onLeave={() => setActiveIdx(null)}
                onClick={(i) => setActiveIdx((cur) => (cur === i ? null : i))}
              />

              <XAxisLabels
                testId="deficit-x-axis"
                labels={xLabels}
                y={H - PB + 14}
              />
            </svg>

            {active && activeIdx !== null && (
              <ChartTooltip
                testId="deficit-tooltip"
                leftPct={(xs[activeIdx] / W) * 100}
                topPct={(zeroY / H) * 100}
              >
                <div className="font-medium text-text-primary">
                  {formatTooltipDate(active.date)}
                </div>
                {active.is_empty_day ? (
                  <div className="text-text-dim">
                    Incomplete tracking — log or skip breakfast, lunch, and
                    dinner so this day counts toward your deficit.
                  </div>
                ) : (
                  <>
                    <div className="text-text-secondary">
                      {tooltipBody(active).signed}
                    </div>
                    <div className="text-text-dim">
                      Diet: {tooltipBody(active).diet >= 0 ? "+" : "−"}
                      {Math.abs(
                        Math.round(tooltipBody(active).diet),
                      ).toLocaleString()}
                      {" · "}
                      Activity: +
                      {Math.round(
                        tooltipBody(active).workouts,
                      ).toLocaleString()}
                    </div>
                  </>
                )}
              </ChartTooltip>
            )}
          </div>
        </>
      )}
    </section>
  );
}
