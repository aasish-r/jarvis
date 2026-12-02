import { useState } from "react";
import type { ReactElement } from "react";
import { useQuery } from "@tanstack/react-query";
import { getGoalHistory } from "../api/progress";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import type {
  GoalHistoryDoneItem,
  GoalHistoryResponse,
} from "../types/progress";
import { Button, EmptyState, IconButton, LoadingText, Text } from "../ui";
import { cn } from "../ui";

export interface GoalHistoryProps {
  /** The selected goal; its history rolls up every descendant goal. */
  goalId: string;
}

/** The owner's local month of `iso`, as `YYYY-MM`. */
function monthOf(iso: string): string {
  return iso.slice(0, 7);
}

/** First and last local date of a `YYYY-MM` month. */
function monthWindow(month: string): { start: string; end: string } {
  const [year, mon] = month.split("-").map(Number);
  return {
    start: `${month}-01`,
    end: formatLocalDate(new Date(year, mon, 0)),
  };
}

function shiftMonth(month: string, delta: number): string {
  const [year, mon] = month.split("-").map(Number);
  return monthOf(formatLocalDate(new Date(year, mon - 1 + delta, 1)));
}

/**
 * The goal-history read both History and Progress notes share: one request per
 * goal and month, refreshed by the `tasks`, `goals` and `progress` Effects.
 * `month` is a local `YYYY-MM`, never derived from UTC.
 */
function useGoalHistory(goalId: string, month: string) {
  const { start, end } = monthWindow(month);
  return useQuery<GoalHistoryResponse>({
    queryKey: queryKeys.progress.goalHistory(goalId, month),
    queryFn: () => getGoalHistory({ goalId, start, end }),
  });
}

/** Monday-first cells of a month: `null` pads, otherwise a local ISO date. */
function buildGrid(month: string): Array<string | null> {
  const { start, end } = monthWindow(month);
  const lead = (new Date(`${start}T12:00:00`).getDay() + 6) % 7;
  const length = Number(end.slice(8));
  return [
    ...Array.from({ length: lead }, () => null),
    ...Array.from(
      { length },
      (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`,
    ),
  ];
}

function longDate(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
}

function monthTitle(month: string): string {
  return new Date(`${month}-01T12:00:00`).toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
  });
}

const WEEKDAYS = ["M", "T", "W", "T", "F", "S", "S"];

function DoneRow({
  item,
  goalId,
}: {
  item: GoalHistoryDoneItem;
  goalId: string;
}): ReactElement {
  const kind = item.kind === "habit" ? "Habit" : "Task";
  const secondary =
    item.goal_id !== goalId ? `${kind} · ${item.goal_name}` : kind;
  return (
    <li className="flex items-start gap-2">
      <Text tone="gold" aria-hidden="true">
        ✓
      </Text>
      <div className="min-w-0">
        <Text as="p" variant="body">
          {item.title}
        </Text>
        <Text as="p" variant="muted">
          {secondary}
        </Text>
      </div>
    </li>
  );
}

function GoalHistoryMonth({ goalId }: GoalHistoryProps): ReactElement {
  const today = todayLocalIso();
  const [month, setMonth] = useState(monthOf(today));
  const [selected, setSelected] = useState(today);
  const { data, isPending } = useGoalHistory(goalId, month);

  const doneByDate = new Map<string, GoalHistoryDoneItem[]>();
  for (const day of data?.days ?? []) doneByDate.set(day.date, day.done);

  function changeMonth(delta: number) {
    const next = shiftMonth(month, delta);
    setMonth(next);
    setSelected(monthOf(today) === next ? today : `${next}-01`);
  }

  const dayItems = doneByDate.get(selected) ?? [];

  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div>
        <div className="mb-2 flex items-center justify-between">
          <IconButton
            label="Previous month"
            size="md"
            onClick={() => changeMonth(-1)}
          >
            ‹
          </IconButton>
          <Text as="h3" variant="body-strong">
            {monthTitle(month)}
          </Text>
          <IconButton
            label="Next month"
            size="md"
            onClick={() => changeMonth(1)}
          >
            ›
          </IconButton>
        </div>
        <div className="grid grid-cols-7 gap-1 text-center">
          {WEEKDAYS.map((day, index) => (
            <Text key={`${day}-${index}`} variant="micro">
              {day}
            </Text>
          ))}
        </div>
        <div className="mt-1 grid grid-cols-7 gap-1">
          {buildGrid(month).map((iso, index) => {
            if (!iso) return <span key={`pad-${index}`} aria-hidden="true" />;
            const future = iso > today;
            const filled = !future && (doneByDate.get(iso)?.length ?? 0) > 0;
            return (
              <Button
                key={iso}
                variant="text"
                size="sm"
                data-testid={`goal-history-day-${iso}`}
                data-filled={filled ? "true" : "false"}
                aria-label={longDate(iso)}
                aria-pressed={iso === selected}
                aria-current={iso === today ? "date" : undefined}
                disabled={future}
                onClick={() => setSelected(iso)}
                className={cn(
                  "h-9 w-full rounded-md text-text-primary hover:no-underline",
                  filled && "bg-accent-gold-pale",
                  iso === today && "ring-1 ring-accent-gold-dark",
                  iso === selected && "font-semibold underline",
                  future && "text-text-disabled",
                )}
              >
                {Number(iso.slice(8))}
              </Button>
            );
          })}
        </div>
      </div>
      <div data-testid="goal-history-day-panel">
        <Text as="h3" variant="body-strong">
          {longDate(selected)}
        </Text>
        <Text as="p" variant="micro" className="mb-2 mt-3">
          Done
        </Text>
        {isPending ? (
          <LoadingText />
        ) : dayItems.length === 0 ? (
          <EmptyState>Nothing done for this goal on this day.</EmptyState>
        ) : (
          <ul className="flex flex-col gap-2">
            {dayItems.map((item, index) => (
              <DoneRow
                key={`${item.kind}-${item.series_id ?? item.task_id}-${index}`}
                item={item}
                goalId={goalId}
              />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/**
 * The Goals page's **History** section (#554): a Monday-first month calendar of
 * the days something was done for the goal, and beside it the selected day's
 * **Done** list (finished habits and linked tasks, ticked). Reads
 * `getGoalHistory` under `queryKeys.progress.goalHistory(goalId, month)`.
 */
export function GoalHistory({ goalId }: GoalHistoryProps): ReactElement {
  return <GoalHistoryMonth key={goalId} goalId={goalId} />;
}
