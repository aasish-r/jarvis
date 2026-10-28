import { Button, Input } from "../ui";
import {
  MIN_QUOTA_TARGET,
  QUOTA_PERIOD_MONTH,
  QUOTA_PERIOD_WEEK,
  WEEKDAY_LETTER,
  cadenceLabel,
  changeFrequency,
  changeToQuota,
  isQuotaRule,
  maxQuotaTarget,
  quotaTarget,
  recurrenceEndMode,
  validateRecurrence,
  withQuotaPeriod,
  withQuotaTarget,
  type RecurrenceEndMode,
} from "../lib/recurrence";
import type {
  QuotaPeriod,
  RecurrenceFreq,
  RecurrenceInput,
} from "../types/recurrence";

/** The edit-time frequency row: the three fixed-date frequencies plus quota. */
type CadenceChoice = RecurrenceFreq | "quota";

const FREQUENCIES: Array<{ value: RecurrenceFreq; label: string }> = [
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
];

const QUOTA_CHOICE: { value: CadenceChoice; label: string } = {
  value: "quota",
  label: "N times a week/month",
};

/** A quota counts within a week or a month; both name no day. */
const QUOTA_PERIODS: Array<{ value: QuotaPeriod; label: string }> = [
  { value: QUOTA_PERIOD_WEEK, label: "Week" },
  { value: QUOTA_PERIOD_MONTH, label: "Month" },
];

const END_MODES: Array<{ value: RecurrenceEndMode; label: string }> = [
  { value: "never", label: "Never" },
  { value: "on", label: "On date" },
  { value: "after", label: "After N" },
];

interface Props {
  value: RecurrenceInput;
  startDate?: string;
  onChange: (rule: RecurrenceInput) => void;
  onSave: () => void;
  onRemove: () => void;
  onCancel: () => void;
  presentation?: "inline" | "modal";
  /**
   * Quiet copy explaining what stopping the repeat leaves behind. The task
   * surfaces pass it; the Planner's inline editor leaves it unset.
   */
  removeHint?: string;
  /**
   * Whether this surface may express a quota ("N times a week, any day"). The
   * Planner's slot form passes false: a planner slot is a fixed place on a day
   * and can never express an anytime cadence.
   */
  allowQuota?: boolean;
}

function SegmentedRow<T extends string>({
  options,
  selected,
  onSelect,
  label,
}: {
  options: Array<{ value: T; label: string }>;
  selected: T;
  onSelect: (value: T) => void;
  label: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex overflow-hidden rounded-md border border-border-default"
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={selected === option.value}
          onClick={() => onSelect(option.value)}
          className={`flex-1 border-r border-border-default px-2 py-1.5 text-tiny last:border-r-0 transition-colors ${
            selected === option.value
              ? "bg-accent-gold-pale font-medium text-accent-gold-dark"
              : "bg-bg-card text-text-muted hover:bg-bg-chip"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function RepeatEditor({
  value,
  startDate,
  onChange,
  onSave,
  onRemove,
  onCancel,
  presentation = "inline",
  removeHint,
  allowQuota = true,
}: Props) {
  const error = validateRecurrence(value);
  const endMode = recurrenceEndMode(value);
  const quota = isQuotaRule(value);
  const target = quotaTarget(value);
  const period: QuotaPeriod =
    value.period === QUOTA_PERIOD_MONTH
      ? QUOTA_PERIOD_MONTH
      : QUOTA_PERIOD_WEEK;
  const maxTarget = maxQuotaTarget(period);
  const choices: Array<{ value: CadenceChoice; label: string }> = allowQuota
    ? [...FREQUENCIES, QUOTA_CHOICE]
    : FREQUENCIES;
  const unit =
    value.freq === "daily" ? "day" : value.freq === "weekly" ? "week" : "month";

  const setCadence = (choice: CadenceChoice) => {
    if (choice === "quota") {
      onChange(changeToQuota(value));
      return;
    }
    onChange(changeFrequency(value, choice, startDate));
  };

  const setInterval = (raw: string) => {
    const parsed = Number.parseInt(raw, 10);
    onChange({ ...value, interval: Number.isNaN(parsed) ? 1 : parsed });
  };

  const setEndMode = (mode: RecurrenceEndMode) => {
    if (mode === "never") {
      onChange({ ...value, until: null, count: null });
      return;
    }
    if (mode === "on") {
      onChange({
        ...value,
        count: null,
        until: value.until ?? startDate ?? null,
      });
      return;
    }
    onChange({ ...value, until: null, count: value.count ?? 10 });
  };

  return (
    <div
      className={
        presentation === "modal"
          ? ""
          : "rounded-lg border border-border-default bg-bg-edit p-3"
      }
    >
      {presentation !== "modal" && (
        <p className="mb-2 text-tiny font-medium text-text-primary">Repeat</p>
      )}

      <div className="mb-2">
        <SegmentedRow
          label="Frequency"
          options={choices}
          selected={quota ? "quota" : value.freq}
          onSelect={setCadence}
        />
      </div>

      {quota && (
        <div className="mb-2">
          <p className="mb-1 text-micro uppercase tracking-label text-text-dim">
            Count within
          </p>
          <div className="mb-2">
            <SegmentedRow
              label="Quota period"
              options={QUOTA_PERIODS}
              selected={period}
              onSelect={(next) => onChange(withQuotaPeriod(value, next))}
            />
          </div>
          <p className="mb-1 text-micro uppercase tracking-label text-text-dim">
            Target
          </p>
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              type="button"
              aria-label="Decrease target"
              disabled={target <= MIN_QUOTA_TARGET}
              onClick={() => onChange(withQuotaTarget(value, target - 1))}
            >
              −
            </Button>
            <span
              aria-label="Quota target"
              aria-live="polite"
              className="text-tiny font-medium text-text-primary"
            >
              {cadenceLabel(value)}
            </span>
            <Button
              variant="ghost"
              size="sm"
              type="button"
              aria-label="Increase target"
              disabled={target >= maxTarget}
              onClick={() => onChange(withQuotaTarget(value, target + 1))}
            >
              +
            </Button>
          </div>
          <p className="mt-1 text-tiny text-text-dim">
            any day counts — nothing is planned for a specific day
          </p>
        </div>
      )}

      {value.freq === "weekly" && !quota && (
        <div className="mb-2">
          <p className="mb-1 text-micro uppercase tracking-label text-text-dim">
            Repeat on
          </p>
          <div className="flex gap-1">
            {WEEKDAY_LETTER.map((letter, day) => {
              const on = value.weekdays.includes(day);
              return (
                <button
                  key={`${letter}-${day}`}
                  type="button"
                  aria-label={`Day ${day}`}
                  aria-pressed={on}
                  onClick={() =>
                    onChange({
                      ...value,
                      weekdays: on
                        ? value.weekdays.filter((item) => item !== day)
                        : [...value.weekdays, day],
                    })
                  }
                  className={`h-7 w-7 rounded-sm border text-tiny transition-colors ${
                    on
                      ? "border-accent-gold-soft bg-accent-gold-pale font-medium text-accent-gold-dark"
                      : "border-border-default bg-bg-card text-text-muted hover:border-accent-gold-pale"
                  }`}
                >
                  {letter}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {value.freq === "monthly" && !quota && (
        <div className="mb-2 flex items-center gap-2">
          <p className="text-micro uppercase tracking-label text-text-dim">
            On day
          </p>
          <Input
            className="w-16"
            type="number"
            min={1}
            max={31}
            aria-label="Day of month"
            value={value.month_day ?? ""}
            onChange={(event) => {
              const parsed = Number.parseInt(event.target.value, 10);
              onChange({
                ...value,
                month_day: Number.isNaN(parsed) ? null : parsed,
              });
            }}
          />
        </div>
      )}

      {!quota && (
        <div className="mb-2 flex items-end gap-2">
          <label className="block text-micro uppercase tracking-label text-text-dim">
            Every
            <Input
              className="mt-1 w-16"
              type="number"
              min={1}
              max={52}
              aria-label="Repeat interval"
              value={value.interval}
              onChange={(event) => setInterval(event.target.value)}
            />
          </label>
          <span className="pb-2 text-tiny text-text-muted">
            {unit}
            {value.interval === 1 ? "" : "s"}
          </span>
          <span className="ml-auto pb-2 text-tiny text-text-dim">
            {cadenceLabel(value)}
          </span>
        </div>
      )}

      <div className="mb-2">
        <p className="mb-1 text-micro uppercase tracking-label text-text-dim">
          Ends
        </p>
        <SegmentedRow
          label="Ends"
          options={END_MODES}
          selected={endMode}
          onSelect={setEndMode}
        />
      </div>

      {endMode === "on" && (
        <Input
          className="mb-2"
          type="date"
          aria-label="Repeat until date"
          value={value.until ?? ""}
          onChange={(event) =>
            onChange({ ...value, until: event.target.value || null })
          }
        />
      )}

      {endMode === "after" && (
        <div className="mb-2 flex items-center gap-2">
          <Input
            className="w-16"
            type="number"
            min={1}
            aria-label="Repeat count"
            value={value.count ?? ""}
            onChange={(event) => {
              const parsed = Number.parseInt(event.target.value, 10);
              onChange({
                ...value,
                count: Number.isNaN(parsed) ? null : parsed,
              });
            }}
          />
          <span className="text-tiny text-text-muted">times</span>
        </div>
      )}

      {error && <p className="mb-2 text-tiny text-accent-red">{error}</p>}

      <div className="flex items-center justify-between gap-2">
        <Button variant="text" size="sm" type="button" onClick={onRemove}>
          Remove repeat
        </Button>
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" type="button" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            variant="gold"
            size="sm"
            type="button"
            disabled={error !== null}
            onClick={onSave}
          >
            Save repeat
          </Button>
        </div>
      </div>

      {removeHint && (
        <p className="mt-2 text-tiny italic text-text-dim">{removeHint}</p>
      )}
    </div>
  );
}
