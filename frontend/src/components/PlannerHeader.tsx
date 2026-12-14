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
  /** Life-area segmented control; omitted when the page has no filter. */
  lifeAreaOptions?: LifeAreaOption[];
  lifeAreaValue?: string;
  onLifeAreaChange?: (value: string) => void;
}

function todayDate(): string {
  return todayLocalIso();
}

export function PlannerHeader({
  selectedDate,
  onSelectDate,
  onStartFocus,
  hasRunningFocus = false,
  isStartingFocus = false,
  startFocusError = false,
  lifeAreaOptions,
  lifeAreaValue,
  onLifeAreaChange,
}: Props) {
  const today = todayDate();
  const showStart =
    selectedDate === today && !hasRunningFocus && Boolean(onStartFocus);
  const showError = showStart && startFocusError;

  return (
    <div className="sticky top-0 z-10 bg-bg-page px-4 py-3 border-b border-border-subtle">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="font-serif text-display font-normal text-text-primary">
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
                    "min-h-11 rounded-pill px-4 py-1 text-body-sm transition-colors",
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
            className="min-h-11 rounded-md bg-bg-button-primary px-4 py-1.5 text-body-sm font-medium text-text-oncard-dark transition-colors hover:bg-accent-umber disabled:cursor-wait disabled:opacity-60"
          >
            {isStartingFocus ? "Starting focus..." : "Start focus"}
          </button>
        )}
      </div>

      {/* "Back to today" lives in the DateStrip itself, so only the focus
          error needs a line under the row. */}
      {showError && (
        <p className="mt-2 text-body-sm text-accent-red">
          Couldn't start focus. Try again.
        </p>
      )}
    </div>
  );
}
