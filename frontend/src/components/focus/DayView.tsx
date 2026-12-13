import type { FocusDay, FocusTodayBlock } from "../../types/mental";
import { Card, Chip, EmptyState, SectionLabel, Text } from "../../ui";
import { Figure } from "./FiguresRow";
import { clock, minutesLabel } from "./format";

const W = 640;
const PL = 8;
const PR = 8;

function minuteOf(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

function nowMinute(): number {
  const now = new Date();
  return now.getHours() * 60 + now.getMinutes();
}

/** The four figures of the chosen day. */
function DayFigures({ day }: { day: FocusDay }) {
  const target = day.target_minutes;
  const reached = target !== null && day.focused_minutes >= target;
  return (
    <div
      className="grid grid-cols-2 gap-3 md:grid-cols-4"
      data-testid="focus-figures"
    >
      <Figure
        testId="figure-focused"
        label="Focused"
        value={minutesLabel(day.focused_minutes)}
        sub={
          target === null
            ? "No target set"
            : `target ${minutesLabel(target)}${reached ? ", reached" : ""}`
        }
      />
      <Figure
        testId="figure-blocks"
        label="Blocks"
        value={String(day.block_count)}
        sub={`${minutesLabel(day.planned_minutes)} planned`}
      />
      <Figure
        testId="figure-opens"
        label="Opens during focus"
        value={String(day.in_focus_opens)}
        sub={day.in_focus_opens === 0 ? "None" : "Tracked apps and sites"}
      />
      <Figure
        testId="figure-outside"
        label="Outside focus"
        value={`${day.outside_minutes} min`}
        sub="Not counted against you"
      />
    </div>
  );
}

/**
 * "Plan and worked": the 07:00 to 23:00 timeline of the day's focus blocks, the
 * planned window above and the worked part below, with the day's tracked-app
 * opens as ticks. A running block is a marker only (its Finish is the top
 * bar's); a dropped block is dashed.
 */
function Timeline({ day, now }: { day: FocusDay; now: number | null }) {
  const { detail } = day;
  const from = detail.ribbon_start_hour * 60;
  const to = detail.ribbon_end_hour * 60;
  const x = (minute: number) =>
    PL +
    ((Math.min(Math.max(minute, from), to) - from) / (to - from)) *
      (W - PL - PR);
  const hours: number[] = [];
  for (let h = detail.ribbon_start_hour; h <= detail.ribbon_end_hour; h += 2) {
    hours.push(h);
  }
  return (
    <>
      <div className="mt-2 flex gap-4" aria-hidden="true">
        <Text variant="micro">
          <span className="mr-1 inline-block size-2 border border-accent-gold align-middle" />
          Planned
        </Text>
        <Text variant="micro">
          <span className="mr-1 inline-block size-2 bg-accent-gold align-middle" />
          Worked
        </Text>
      </div>
      <svg
        viewBox={`0 0 ${W} 74`}
        className="mt-1 h-auto w-full"
        role="img"
        aria-label="Plan and worked, 07:00 to 23:00"
        data-testid="focus-timeline"
      >
        {detail.blocks.map((b) => {
          const start = minuteOf(b.start_time);
          const dropped = b.status === "cancelled";
          const running = b.status === "in_progress";
          const end = running
            ? start + b.planned_minutes
            : minuteOf(b.end_time);
          return (
            <g key={b.id} data-testid={`timeline-block-${b.id}`}>
              <rect
                x={x(start)}
                y={6}
                width={Math.max(2, x(end) - x(start))}
                height={16}
                rx={3}
                strokeDasharray={dropped ? "4 3" : undefined}
                className="fill-transparent stroke-accent-gold"
              >
                <title>{`${b.title} ${b.start_time}–${b.end_time}${dropped ? " (dropped)" : ""}`}</title>
              </rect>
              {!dropped && (
                <rect
                  x={x(start)}
                  y={26}
                  width={Math.max(2, x(start + b.focused_minutes) - x(start))}
                  height={16}
                  rx={3}
                  className="fill-accent-gold"
                />
              )}
              {running && (
                <circle
                  data-testid="timeline-running-marker"
                  cx={x(end)}
                  cy={34}
                  r={5}
                  className="fill-accent-umber"
                />
              )}
            </g>
          );
        })}
        {detail.marks.map((m, i) => (
          <rect
            key={`${m.minute}-${i}`}
            x={x(m.minute) - 1.5}
            y={m.in_focus ? 6 : 48}
            width={3}
            height={m.in_focus ? 36 : 8}
            className={m.in_focus ? "fill-accent-umber" : "fill-text-dim"}
            data-testid={m.in_focus ? "ribbon-distraction" : "ribbon-outside"}
          >
            <title>{`${clock(m.minute)} ${m.label} · ${minutesLabel(m.minutes)}`}</title>
          </rect>
        ))}
        {now !== null && now >= from && now <= to && (
          <line
            data-testid="timeline-now"
            x1={x(now)}
            x2={x(now)}
            y1={2}
            y2={58}
            className="stroke-text-primary"
            strokeWidth={1}
          />
        )}
        {hours.map((h) => (
          <text
            key={h}
            x={x(h * 60)}
            y={72}
            textAnchor="middle"
            className="fill-text-dim text-xs tabular-nums"
          >
            {`${String(h).padStart(2, "0")}:00`}
          </text>
        ))}
      </svg>
      {now !== null && (
        <Text variant="micro" className="block tabular-nums">
          Now {clock(now)}
        </Text>
      )}
    </>
  );
}

function BlockRow({ block: b }: { block: FocusTodayBlock }) {
  const dropped = b.status === "cancelled";
  const running = b.status === "in_progress";
  const ratings = b.check_in
    ? [
        b.check_in.focus_rating !== null &&
          `focus ${b.check_in.focus_rating}/5`,
        b.check_in.work_rating !== null && `work ${b.check_in.work_rating}/5`,
      ].filter(Boolean)
    : [];
  return (
    <li className="py-2" data-testid={`day-block-${b.id}`}>
      <div className="flex flex-wrap items-baseline gap-x-3">
        <Text variant="muted" className="tabular-nums">
          {running ? `${b.start_time}–` : `${b.start_time}–${b.end_time}`}
        </Text>
        <Text variant="body-strong">{b.title}</Text>
        <Text variant="muted" className="tabular-nums">
          {dropped
            ? "Dropped"
            : running
              ? `${minutesLabel(b.planned_minutes)} so far`
              : `worked ${minutesLabel(b.focused_minutes)} of ${minutesLabel(b.planned_minutes)}`}
        </Text>
        {running && <Chip variant="gold">Running</Chip>}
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

function pausesLine(day: FocusDay): string {
  const { total, answered } = day.pause_counts;
  if (total === 0) return "No pauses.";
  if (answered === total) {
    return total === 1
      ? "You answered the pause."
      : `You answered all ${total}.`;
  }
  return `You answered ${answered} of ${total}.`;
}

const OUTCOME_WORDS = { back: "Went back to work", skip: "Skipped" } as const;

/**
 * The Day view: the chosen day's figures, the plan-and-worked timeline, the
 * pauses during focus with the owner's answers. "Next to try" is the page's
 * own card, rendered after this by the page. A past day with no focus reads as
 * an empty state.
 */
export function DayView({ day }: { day: FocusDay }) {
  const { detail } = day;
  const empty = detail.blocks.length === 0 && day.pauses.length === 0;
  const now = day.date === day.today ? nowMinute() : null;
  return (
    <>
      <DayFigures day={day} />
      <Card as="section" aria-label="Plan and worked" data-testid="focus-day">
        <SectionLabel as="h2">Plan and worked</SectionLabel>
        {empty ? (
          <EmptyState className="mt-2">No focus on this day.</EmptyState>
        ) : (
          <>
            <Timeline day={day} now={now} />
            <ul className="mt-2 divide-y divide-border-subtle">
              {detail.blocks.map((b) => (
                <BlockRow key={b.id} block={b} />
              ))}
            </ul>
          </>
        )}
      </Card>
      <Card
        as="section"
        aria-label="Pauses during focus"
        data-testid="focus-pauses"
      >
        <SectionLabel as="h2">Pauses during focus</SectionLabel>
        <Text variant="muted" className="mt-1 block">
          {pausesLine(day)}
        </Text>
        {day.pauses.length > 0 && (
          <ul className="mt-2 divide-y divide-border-subtle">
            {day.pauses.map((p) => (
              <li key={p.id} className="py-2">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <Text variant="muted" className="tabular-nums">
                    {p.time}
                  </Text>
                  <Text variant="body-strong">{p.label}</Text>
                </div>
                <Text variant="quote" className="block">
                  {p.outcome === "answered" && p.answer
                    ? `“${p.answer}”`
                    : (OUTCOME_WORDS[p.outcome as "back" | "skip"] ??
                      "Answered")}
                </Text>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
