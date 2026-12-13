import { useMemo, useState } from "react";
import { useDayPlan } from "../../hooks/useDayPlan";
import { useFinanceBills } from "../../hooks/useFinance";
import type { BoardCoachState } from "../../hooks/useBoardCoach";
import { suggestionAccept } from "../../lib/boardSuggestion";
import type { QuotaCard } from "../../types/tasks";
import type { WhiteboardRead } from "../../types/whiteboard";
import { Button, Heading, Text } from "../../ui";

interface Props {
  board: WhiteboardRead;
  coach: BoardCoachState;
  /** Views already on a Home screen; their facts are not repeated here. */
  addedViewIds: ReadonlySet<string>;
}

interface NextEvent {
  title: string;
  when: string;
}

function clock(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** The next planned block or calendar event that has not started yet. */
function useNextEvent(day: string): NextEvent | null {
  const { dayPlan } = useDayPlan(day);
  const [now] = useState(() => Date.now());
  return useMemo(() => {
    if (!dayPlan) return null;
    const events: { title: string; start: number; end: number | null }[] = [];
    for (const block of dayPlan.scheduled_blocks) {
      if (block.status === "done" || block.status === "cancelled") continue;
      events.push({
        title: block.title,
        start: new Date(block.starts_at).getTime(),
        end: block.ends_at ? new Date(block.ends_at).getTime() : null,
      });
    }
    for (const event of dayPlan.gcal_events) {
      const start = event.start as { dateTime?: string } | string | undefined;
      const end = event.end as { dateTime?: string } | string | undefined;
      const startIso = typeof start === "string" ? start : start?.dateTime;
      const endIso = typeof end === "string" ? end : end?.dateTime;
      const title = event.summary ?? event.title;
      if (typeof title !== "string" || !startIso) continue;
      events.push({
        title,
        start: new Date(startIso).getTime(),
        end: endIso ? new Date(endIso).getTime() : null,
      });
    }
    const next = events
      .filter((event) => event.start >= now)
      .sort((a, b) => a.start - b.start)[0];
    if (!next) return null;
    const startIso = new Date(next.start).toISOString();
    return {
      title: next.title,
      when: next.end
        ? `${clock(startIso)}–${clock(new Date(next.end).toISOString())}`
        : clock(startIso),
    };
  }, [dayPlan, now]);
}

/** A habit is due today when finishing on pace needs a completion today. */
function habitDueToday(quota: QuotaCard, day: string): boolean {
  if (quota.met || quota.remaining <= 0) return false;
  const end = new Date(`${quota.period_end}T00:00:00Z`).getTime();
  const today = new Date(`${day}T00:00:00Z`).getTime();
  const daysLeft = Math.floor((end - today) / 86_400_000) + 1;
  return quota.remaining >= daysLeft;
}

/**
 * The right column of screen 1: only what is relevant now. The calendar line,
 * the coach line and a bill or habit appear when there is something to say; a
 * bill or habit not due today has no card.
 */
export function TodaySide({ board, coach, addedViewIds }: Props) {
  const day = board.date;
  const nextEvent = useNextEvent(day);
  const { data: bills } = useFinanceBills();
  const dueBills = (bills ?? []).filter(
    (bill) => bill.is_active && bill.next_due_on === day && !bill.paid_on,
  );
  const dueHabits = (board.quotas ?? []).filter((quota) =>
    habitDueToday(quota, day),
  );
  const suggestion = coach.suggestions[0] ?? null;
  const accept = suggestion ? suggestionAccept(suggestion) : null;
  const coachLine = coach.ambientLine ?? suggestion?.title ?? null;
  // A calendar or whiteboard view added to Home carries these facts itself.
  const showCalendar =
    nextEvent !== null && !addedViewIds.has("planner.dayCalendar");
  const showCoach = coachLine !== null && !addedViewIds.has("tasks.whiteboard");

  if (
    !showCalendar &&
    !showCoach &&
    dueBills.length === 0 &&
    dueHabits.length === 0
  ) {
    return null;
  }

  return (
    <aside aria-label="For now" className="flex flex-col gap-6">
      {showCalendar ? (
        <section aria-labelledby="home-next">
          <Heading as="h3" variant="rail" id="home-next">
            Next on the calendar
          </Heading>
          <Text as="p" variant="body">
            {nextEvent.title}
          </Text>
          <Text as="p" variant="muted">
            {nextEvent.when}
          </Text>
        </section>
      ) : null}
      {showCoach ? (
        <section aria-labelledby="home-coach">
          <Heading as="h3" variant="rail" id="home-coach">
            Coach
          </Heading>
          <Text as="p" variant="body">
            {coachLine}
          </Text>
          {suggestion ? (
            <div className="mt-2 flex flex-wrap gap-2">
              {accept ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => void coach.acceptSuggestion(suggestion)}
                >
                  {accept.label}
                </Button>
              ) : null}
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void coach.discussSuggestion(suggestion)}
              >
                Discuss
              </Button>
            </div>
          ) : null}
        </section>
      ) : null}
      {dueBills.map((bill) => (
        <section key={bill.id} aria-label={`Bill due today: ${bill.name}`}>
          <Heading as="h3" variant="rail">
            Bill due today
          </Heading>
          <Text as="p" variant="body">
            {bill.name}
          </Text>
        </section>
      ))}
      {dueHabits.map((quota) => (
        <section key={quota.series_id} aria-label={`Habit: ${quota.title}`}>
          <Heading as="h3" variant="rail">
            Habit
          </Heading>
          <Text as="p" variant="body">
            {quota.title}
          </Text>
          <Text as="p" variant="muted">
            {quota.progress_label}
          </Text>
        </section>
      ))}
    </aside>
  );
}
