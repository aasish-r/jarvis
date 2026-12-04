import type { FocusWeekDay } from "../../types/mental";
import { dayMonth, WEEKDAYS, weekdayIndex } from "./format";

const W = 640;
const PL = 36;
const PR = 56;
const PT = 12;
const PB = 22;

export type BarTone = "gold" | "red" | "neutral";

const TONE_FILL: Record<BarTone, string> = {
  gold: "fill-accent-gold",
  red: "fill-accent-red-dark",
  neutral: "fill-text-dim",
};

function niceMax(value: number): number {
  if (value <= 4) return Math.max(value, 1);
  const pow = 10 ** Math.floor(Math.log10(value));
  const step = value / pow <= 2 ? pow / 2 : value / pow <= 5 ? pow : pow * 2;
  return Math.ceil(value / step) * step;
}

interface Props {
  /** One measure; every chart gets the same day columns. */
  days: FocusWeekDay[];
  measure: (day: FocusWeekDay) => number;
  tone: BarTone;
  /** The exact values shown on hover. */
  title: (day: FocusWeekDay) => string;
  today: string;
  changeStart?: string | null;
  /** A dashed line with its label at the right end (focused time only). */
  target?: { minutes: number; label: string } | null;
  format?: (n: number) => string;
  ariaLabel: string;
  testId: string;
  height?: number;
}

/**
 * One measure over the day columns: hand-built SVG, a single y-scale, at most
 * three labelled gridlines, lighter weekends, a hover title on every bar, the
 * day label under today and a marker under the day this week's change started.
 */
export function DayBars({
  days,
  measure,
  tone,
  title,
  today,
  changeStart,
  target,
  format = (n) => String(Math.round(n)),
  ariaLabel,
  testId,
  height = 140,
}: Props) {
  const plotH = height - PT - PB;
  const values = days.map((d) => (d.future ? 0 : measure(d)));
  const top = niceMax(Math.max(1, ...values, target?.minutes ?? 0));
  const slot = (W - PL - PR) / Math.max(1, days.length);
  const barW = Math.min(36, slot * 0.6);
  const y = (v: number) => PT + plotH - (v / top) * plotH;
  const month = days.length > 8;
  const grid = [top / 2, top];

  return (
    <svg
      viewBox={`0 0 ${W} ${height}`}
      className="h-auto w-full"
      role="img"
      aria-label={ariaLabel}
      data-testid={testId}
    >
      {days.map((day, i) => {
        const wd = weekdayIndex(day.day);
        return wd >= 5 ? (
          <rect
            key={`we-${day.day}`}
            x={PL + slot * i}
            y={PT}
            width={slot}
            height={plotH}
            className="fill-bg-rail"
          />
        ) : null;
      })}
      {grid.map((g) => (
        <g key={g}>
          <line
            x1={PL}
            x2={W - PR}
            y1={y(g)}
            y2={y(g)}
            className="stroke-border-subtle"
          />
          <text
            x={PL - 4}
            y={y(g) + 3}
            textAnchor="end"
            className="fill-text-dim text-tiny tabular-nums"
          >
            {format(g)}
          </text>
        </g>
      ))}
      <line
        x1={PL}
        x2={W - PR}
        y1={y(0)}
        y2={y(0)}
        className="stroke-border-default"
      />
      {days.map((day, i) => {
        const cx = PL + slot * (i + 0.5);
        const v = values[i];
        const h = (v / top) * plotH;
        const weekend = weekdayIndex(day.day) >= 5;
        const isToday = day.day === today;
        const label = month
          ? weekdayIndex(day.day) === 0
            ? String(Number(day.day.slice(8)))
            : ""
          : WEEKDAYS[weekdayIndex(day.day)];
        return (
          <g key={day.day} data-testid={`${testId}-${day.day}`}>
            <title>{title(day)}</title>
            <rect
              x={PL + slot * i}
              y={PT}
              width={slot}
              height={plotH + PB}
              className="fill-transparent"
            />
            {!day.future && v > 0 && (
              <rect
                x={cx - barW / 2}
                y={y(v)}
                width={barW}
                height={h}
                rx={2}
                className={`${TONE_FILL[tone]} ${weekend ? "opacity-60" : ""}`}
              />
            )}
            {isToday ? (
              <text
                x={cx}
                y={height - 6}
                textAnchor="middle"
                className="fill-text-primary text-tiny font-medium"
              >
                Today
              </text>
            ) : (
              label && (
                <text
                  x={cx}
                  y={height - 6}
                  textAnchor="middle"
                  className="fill-text-dim text-tiny"
                >
                  {label}
                </text>
              )
            )}
            {changeStart === day.day && (
              <g data-testid={`${testId}-change-start`}>
                <line
                  x1={PL + slot * i}
                  x2={PL + slot * i}
                  y1={PT}
                  y2={PT + plotH}
                  className="stroke-accent-gold-dark"
                />
                <text
                  x={PL + slot * i + 3}
                  y={PT + 8}
                  className="fill-accent-gold-dark text-tiny"
                >
                  Change starts {dayMonth(day.day)}
                </text>
              </g>
            )}
          </g>
        );
      })}
      {target && (
        <g data-testid={`${testId}-target`}>
          <line
            x1={PL}
            x2={W - PR}
            y1={y(target.minutes)}
            y2={y(target.minutes)}
            strokeDasharray="4 3"
            className="stroke-accent-gold-dark"
          />
          <text
            x={W - PR + 4}
            y={y(target.minutes) + 3}
            className="fill-accent-gold-dark text-tiny"
          >
            {target.label}
          </text>
        </g>
      )}
    </svg>
  );
}
