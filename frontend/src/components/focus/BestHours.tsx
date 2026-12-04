import type { FocusBestHours } from "../../types/mental";
import { Card, EmptyState, SectionLabel, Text } from "../../ui";
import { minutesLabel, WEEKDAYS } from "./format";

const HOURS = Array.from({ length: 17 }, (_, i) => i + 7);
/** Five steps of one gold hue; the empty step is the page card. */
const STEPS = [
  "fill-bg-chip",
  "fill-accent-gold-pale",
  "fill-accent-gold-soft",
  "fill-accent-gold",
  "fill-accent-gold-dark",
];

function step(value: number, max: number): number {
  if (value <= 0) return 0;
  return Math.min(4, 1 + Math.floor((value / Math.max(max, 1)) * 3.999));
}

/** A weekday × hour grid of focused minutes in one hue, with a legend (AC15). */
export function BestHours({ data }: { data: FocusBestHours }) {
  const cell = 22;
  const left = 34;
  const top = 6;
  const byKey = new Map(
    data.cells.map((c) => [`${c.weekday}-${c.hour}`, c.focused_min]),
  );
  return (
    <Card as="section" aria-label="Best hours" data-testid="focus-best-hours">
      <SectionLabel as="h2">Best hours</SectionLabel>
      {data.cells.length === 0 ? (
        <EmptyState className="mt-2">
          No focused hours this week yet.
        </EmptyState>
      ) : (
        <>
          <svg
            viewBox={`0 0 ${left + HOURS.length * cell} ${top + 7 * cell + 16}`}
            className="mt-2 h-auto w-full"
            role="img"
            aria-label="Focused minutes by weekday and hour"
          >
            {WEEKDAYS.map((name, wd) => (
              <g key={name}>
                <text
                  x={left - 6}
                  y={top + wd * cell + cell * 0.65}
                  textAnchor="end"
                  className="fill-text-dim text-tiny"
                >
                  {name}
                </text>
                {HOURS.map((hour, i) => {
                  const minutes = byKey.get(`${wd}-${hour}`) ?? 0;
                  return (
                    <rect
                      key={hour}
                      x={left + i * cell + 1}
                      y={top + wd * cell + 1}
                      width={cell - 2}
                      height={cell - 2}
                      rx={2}
                      className={STEPS[step(minutes, data.max_minutes)]}
                    >
                      <title>{`${name} ${String(hour).padStart(2, "0")}:00 — ${minutesLabel(minutes)} focused`}</title>
                    </rect>
                  );
                })}
              </g>
            ))}
            {HOURS.filter((h) => h % 2 === 1).map((hour) => (
              <text
                key={hour}
                x={left + (hour - 7) * cell + cell / 2}
                y={top + 7 * cell + 12}
                textAnchor="middle"
                className="fill-text-dim text-tiny tabular-nums"
              >
                {String(hour).padStart(2, "0")}
              </text>
            ))}
          </svg>
          <div className="mt-1 flex items-center gap-2" aria-label="Legend">
            <Text variant="muted">0</Text>
            <svg viewBox="0 0 100 10" className="h-2.5 w-24" aria-hidden>
              {STEPS.map((cls, i) => (
                <rect
                  key={cls}
                  x={i * 20}
                  width={19}
                  height={10}
                  className={cls}
                />
              ))}
            </svg>
            <Text variant="muted" className="tabular-nums">
              {minutesLabel(data.max_minutes)} an hour
            </Text>
          </div>
        </>
      )}
    </Card>
  );
}
