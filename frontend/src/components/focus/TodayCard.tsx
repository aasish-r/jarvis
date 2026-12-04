import type { FocusToday, FocusTodayBlock } from "../../types/mental";
import { Card, EmptyState, SectionLabel, Text } from "../../ui";
import { clock, minutesLabel } from "./format";

const W = 640;
const PL = 8;
const PR = 8;

/** A 07–23 ribbon of focus blocks (dropped dashed) with marks, and a row per block (AC16). */
export function TodayCard({ today }: { today: FocusToday }) {
  const from = today.ribbon_start_hour * 60;
  const to = today.ribbon_end_hour * 60;
  const x = (minute: number) =>
    PL +
    ((Math.min(Math.max(minute, from), to) - from) / (to - from)) *
      (W - PL - PR);
  const minuteOf = (hhmm: string) => {
    const [h, m] = hhmm.split(":").map(Number);
    return h * 60 + m;
  };
  const hours: number[] = [];
  for (let h = today.ribbon_start_hour; h <= today.ribbon_end_hour; h += 2) {
    hours.push(h);
  }
  return (
    <Card as="section" aria-label="Today" data-testid="focus-today">
      <SectionLabel as="h2">Today</SectionLabel>
      {today.blocks.length === 0 ? (
        <EmptyState className="mt-2">No focus blocks today.</EmptyState>
      ) : (
        <>
          <svg
            viewBox={`0 0 ${W} 54`}
            className="mt-2 h-auto w-full"
            role="img"
            aria-label="Focus blocks today"
          >
            {today.blocks.map((b) => {
              const x1 = x(minuteOf(b.start_time));
              const x2 = x(minuteOf(b.end_time));
              const dropped = b.status === "cancelled";
              return (
                <rect
                  key={b.id}
                  x={x1}
                  y={6}
                  width={Math.max(2, x2 - x1)}
                  height={22}
                  rx={3}
                  strokeDasharray={dropped ? "4 3" : undefined}
                  className={
                    dropped
                      ? "fill-transparent stroke-text-dim"
                      : "fill-accent-gold-pale stroke-accent-gold"
                  }
                  data-testid={`ribbon-block-${b.id}`}
                >
                  <title>{`${b.title} ${b.start_time}–${b.end_time}${dropped ? " (dropped)" : ""}`}</title>
                </rect>
              );
            })}
            {today.marks.map((m, i) => (
              <rect
                key={`${m.minute}-${i}`}
                x={x(m.minute) - 1.5}
                y={m.in_focus ? 8 : 32}
                width={3}
                height={m.in_focus ? 18 : 6}
                className={
                  m.in_focus ? "fill-accent-red-dark" : "fill-text-dim"
                }
                data-testid={
                  m.in_focus ? "ribbon-distraction" : "ribbon-outside"
                }
              >
                <title>{`${clock(m.minute)} ${m.label} · ${minutesLabel(m.minutes)}`}</title>
              </rect>
            ))}
            {hours.map((h) => (
              <text
                key={h}
                x={x(h * 60)}
                y={50}
                textAnchor="middle"
                className="fill-text-dim text-tiny tabular-nums"
              >
                {String(h).padStart(2, "0")}
              </text>
            ))}
          </svg>
          <ul className="mt-2 divide-y divide-border-subtle">
            {today.blocks.map((b) => (
              <BlockRow key={b.id} block={b} />
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

function BlockRow({ block: b }: { block: FocusTodayBlock }) {
  const dropped = b.status === "cancelled";
  const ratings = b.check_in
    ? [
        b.check_in.focus_rating !== null &&
          `focus ${b.check_in.focus_rating}/5`,
        b.check_in.work_rating !== null && `work ${b.check_in.work_rating}/5`,
      ].filter(Boolean)
    : [];
  return (
    <li className="py-2" data-testid={`today-block-${b.id}`}>
      <div className="flex flex-wrap items-baseline gap-x-3">
        <Text variant="muted" className="tabular-nums">
          {b.start_time}–{b.end_time}
        </Text>
        <Text variant="body-strong">{b.title}</Text>
        <Text variant="muted" className="tabular-nums">
          {dropped
            ? "Dropped"
            : `${minutesLabel(b.focused_minutes)} of ${minutesLabel(b.planned_minutes)}`}
        </Text>
      </div>
      {b.opens > 0 && (
        <Text variant="muted" className="block tabular-nums">
          {b.breaker_app ? `Broken by ${b.breaker_app}` : "Broken"}
          {b.first_slip_minute !== null
            ? ` · first slip at minute ${b.first_slip_minute}`
            : ""}
          {` · ${b.opens} opens`}
        </Text>
      )}
      {b.check_in && (ratings.length > 0 || b.check_in.note) && (
        <Text variant="muted" className="block">
          Check-in: {ratings.join(" · ")}
          {b.check_in.note
            ? `${ratings.length ? " — " : ""}${b.check_in.note}`
            : ""}
        </Text>
      )}
    </li>
  );
}
