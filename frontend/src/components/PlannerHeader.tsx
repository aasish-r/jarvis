import { useEffect, useState } from "react";
import { todayLocalIso } from "../lib/dates";
import { cn } from "../ui";
import { DateStrip } from "./DateStrip";

export interface LifeAreaOption<T extends string = string> {
  value: T;
  label: string;
}

interface Props {
  selectedDate: string;
  onSelectDate: (date: string) => void;
  onStartFocus?: () => void;
  hasRunningFocus?: boolean;
  isStartingFocus?: boolean;
  startFocusError?: boolean;
  runningFocusId?: string;
  /** Start of the running focus block; drives the elapsed minutes. */
  runningFocusStartsAt?: string;
  onFinishFocus?: (id: string) => void;
  isFinishingFocus?: boolean;
  finishFocusError?: boolean;
  /** Life-area segmented control; omitted when the page has no filter. */
  lifeAreaOptions?: LifeAreaOption[];
  lifeAreaValue?: string;
  onLifeAreaChange?: (value: string) => void;
}

function todayDate(): string {
  return todayLocalIso();
}

function elapsedMinutes(startsAt: string, now: number): number {
  const start = new Date(startsAt).getTime();
  if (Number.isNaN(start)) return 0;
  return Math.max(0, Math.floor((now - start) / 60000));
}

export function PlannerHeader({
  selectedDate,
  onSelectDate,
  onStartFocus,
  hasRunningFocus = false,
  isStartingFocus = false,
  startFocusError = false,
  runningFocusId,
  runningFocusStartsAt,
  onFinishFocus,
  isFinishingFocus = false,
  finishFocusError = false,
  lifeAreaOptions,
  lifeAreaValue,
  onLifeAreaChange,
}: Props) {
  const today = todayDate();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!runningFocusStartsAt) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- refresh the clock when a new block starts
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 60000);
    return () => window.clearInterval(timer);
  }, [runningFocusStartsAt]);

  const showStart =
    selectedDate === today && !hasRunningFocus && Boolean(onStartFocus);
  const showEnd =
    selectedDate === today && Boolean(runningFocusId) && Boolean(onFinishFocus);
  const showError =
    (showStart && startFocusError) || (showEnd && finishFocusError);
  const showBack = selectedDate !== today;

  return (
    <div className="sticky top-0 z-10 bg-bg-page px-4 py-3 border-b border-border-subtle">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="font-serif text-hero font-normal text-text-primary tracking-tight">
          Planner
        </h1>

        <DateStrip
          entryDates={new Set<string>()}
          selectedDate={selectedDate}
          onSelect={onSelectDate}
          allNavigable
        />

        <div className="flex-1" />

        {lifeAreaOptions && onLifeAreaChange && (
          <div className="inline-flex rounded-pill border border-border-default bg-bg-page p-0.5">
            {lifeAreaOptions.map((option) => {
              const selected = lifeAreaValue === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onLifeAreaChange(option.value)}
                  className={cn(
                    "rounded-pill px-3 py-1 text-label transition-colors",
                    selected
                      ? "bg-bg-button-primary text-text-oncard-dark"
                      : "text-text-muted hover:text-text-primary",
                  )}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        )}

        {showStart && (
          <button
            type="button"
            onClick={onStartFocus}
            disabled={isStartingFocus}
            className="rounded-md bg-bg-button-primary px-3 py-1.5 text-label font-medium text-text-oncard-dark transition-colors hover:bg-accent-gold disabled:cursor-wait disabled:opacity-60"
          >
            {isStartingFocus ? "Starting focus..." : "Start focus"}
          </button>
        )}

        {showEnd && runningFocusId && onFinishFocus && (
          <button
            type="button"
            onClick={() => onFinishFocus(runningFocusId)}
            disabled={isFinishingFocus}
            className="inline-flex items-center gap-2 rounded-md border border-accent-gold bg-bg-card px-3 py-1.5 text-label font-medium text-text-primary transition-colors hover:bg-bg-chip disabled:cursor-wait disabled:opacity-60"
          >
            <span
              aria-hidden="true"
              className="h-2 w-2 rounded-full bg-accent-red"
            />
            {isFinishingFocus
              ? "Ending..."
              : runningFocusStartsAt
                ? `End focus · ${elapsedMinutes(runningFocusStartsAt, now)}m`
                : "End focus"}
          </button>
        )}
      </div>

      {(showError || showBack) && (
        <div className="mt-2 flex flex-wrap items-center gap-x-3 text-label">
          {showError && (
            <span className="text-accent-red">
              {showStart && startFocusError
                ? "Couldn't start focus. Try again."
                : "Couldn't end focus. Try again."}
            </span>
          )}
          {showBack && (
            <button
              type="button"
              onClick={() => onSelectDate(today)}
              className="text-accent-gold font-medium hover:underline"
            >
              &larr; Back to today
            </button>
          )}
        </div>
      )}
    </div>
  );
}
