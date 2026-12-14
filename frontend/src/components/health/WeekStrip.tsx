import { addDays } from "../../lib/dates";
import {
  Button,
  IconButton,
  ChevronLeftIcon,
  ChevronRightIcon,
} from "../../ui";
import type { HealthDayPill } from "../../types/healthPage";

interface WeekStripProps {
  week: HealthDayPill[];
  picked: string;
  today: string;
  onPick: (date: string) => void;
}

const WEEKDAY = (iso: string) =>
  new Date(iso + "T12:00:00").toLocaleDateString("en-US", { weekday: "short" });
const DAY_OF_MONTH = (iso: string) => String(Number(iso.slice(8, 10)));
const FULL = (iso: string) =>
  new Date(iso + "T12:00:00").toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  });

/**
 * The 7-day strip under Needs attention (#581): a dot on each day with anything
 * logged, the picked day filled in umber, today outlined. ‹ / › move by a week
 * (› stops at today); Today shows whenever another day is picked.
 */
export function WeekStrip({ week, picked, today, onPick }: WeekStripProps) {
  const lastDay = week[week.length - 1]?.date ?? today;
  const endsToday = lastDay >= today;
  const anchor = picked;
  return (
    <div aria-label="Week" role="group" className="flex items-center gap-1">
      <IconButton
        label="Previous week"
        onClick={() => onPick(addDays(anchor, -7))}
      >
        <ChevronLeftIcon />
      </IconButton>
      <div className="flex min-w-0 flex-1 justify-between gap-1">
        {week.map((pill) => {
          const isPicked = pill.date === picked;
          const isToday = pill.date === today;
          const variant = isPicked
            ? "primary"
            : isToday
              ? "gold-outline"
              : "quiet";
          return (
            <Button
              key={pill.date}
              variant={variant}
              aria-label={`${FULL(pill.date)}${pill.logged ? ", logged" : ""}`}
              aria-pressed={isPicked}
              onClick={() => onPick(pill.date)}
              className="min-w-0 flex-1 flex-col px-1 gap-0"
            >
              <span>{WEEKDAY(pill.date)}</span>
              <span className="text-sm font-medium">
                {DAY_OF_MONTH(pill.date)}
              </span>
              <span
                data-testid={pill.logged ? "day-dot" : undefined}
                aria-hidden
                className={`mt-0.5 h-1.5 w-1.5 rounded-full ${
                  pill.logged
                    ? isPicked
                      ? "bg-text-oncard-dark"
                      : "bg-accent-gold"
                    : ""
                }`}
              />
            </Button>
          );
        })}
      </div>
      <IconButton
        label="Next week"
        disabled={endsToday}
        onClick={() => {
          const next = addDays(anchor, 7);
          onPick(next > today ? today : next);
        }}
      >
        <ChevronRightIcon />
      </IconButton>
      {picked !== today ? (
        <Button variant="text" onClick={() => onPick(today)}>
          Today
        </Button>
      ) : null}
    </div>
  );
}
