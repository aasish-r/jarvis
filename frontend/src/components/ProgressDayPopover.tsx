import type { ProgressDay, ProgressFront } from "../types/api";

interface Props {
  day: ProgressDay;
  fronts: ProgressFront[];
  onClose: () => void;
}

export function ProgressDayPopover({ day, fronts, onClose }: Props) {
  const frontNames = new Map(fronts.map((front) => [front.id, front.name]));

  return (
    <div className="absolute right-0 top-full mt-2 z-40 w-72 rounded-lg border border-border-default bg-bg-card p-3 shadow-floating">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-serif text-sm text-text-primary">
            {day.caption ?? day.date}
          </p>
          <p className="mt-0.5 text-[10px] uppercase tracking-[0.14em] text-text-dim">
            {day.day_type ?? "blank"}
          </p>
        </div>
        <button
          type="button"
          aria-label="Close day details"
          onClick={onClose}
          className="text-text-dim hover:text-text-primary"
        >
          ×
        </button>
      </div>

      {day.front_ids.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {day.front_ids.map((frontId) => (
            <span
              key={frontId}
              className="rounded-full border border-border-subtle bg-bg-chip px-2 py-0.5 text-[10px] text-text-secondary"
            >
              {frontNames.get(frontId) ?? frontId}
            </span>
          ))}
        </div>
      )}

      {day.wins.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs text-text-secondary">
          {day.wins.map((win) => (
            <li key={win} className="leading-snug">
              {win}
            </li>
          ))}
        </ul>
      )}

      {day.challenge && (
        <p className="mt-3 text-xs italic text-text-dim">{day.challenge}</p>
      )}

      <div className="mt-3 grid grid-cols-4 gap-1 text-[10px] text-text-dim">
        <span className={day.quality.goal_evidence ? "text-accent-gold" : ""}>
          proof
        </span>
        <span className={day.quality.plan_integrity ? "text-accent-gold" : ""}>
          plan
        </span>
        <span className={day.quality.focus_depth ? "text-accent-gold" : ""}>
          focus
        </span>
        <span className={day.quality.recovery ? "text-accent-gold" : ""}>
          recover
        </span>
      </div>
    </div>
  );
}

