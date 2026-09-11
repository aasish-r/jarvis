import type { ViewComponentProps } from "./registry";

export interface SleepLogEntry {
  id: string;
  date: string;
  bed_time?: string | null;
  wake_time?: string | null;
  quality_score?: number | null;
  nap_minutes?: number | null;
  notes?: string | null;
}

export interface SleepViewPayload extends Record<string, unknown> {
  logs: SleepLogEntry[];
}

function localDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

function sleepWindow(entry: SleepLogEntry): string | null {
  if (!entry.bed_time && !entry.wake_time) return null;
  return `${entry.bed_time ?? "?"} – ${entry.wake_time ?? "?"}`;
}

export function SleepView({ payload }: ViewComponentProps<SleepViewPayload>) {
  const logs = payload.logs ?? [];
  if (logs.length === 0) {
    return <p className="text-sm italic text-text-dim">No sleep logged yet.</p>;
  }
  return (
    <section data-testid="sleep-view" className="space-y-2">
      <h3 className="text-xs uppercase tracking-wide text-text-dim">Sleep</h3>
      <ul className="space-y-2">
        {logs.map((entry) => (
          <li
            key={entry.id}
            className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
          >
            <div className="flex items-baseline justify-between gap-2">
              <p className="text-sm text-text-primary">{localDate(entry.date)}</p>
              <span className="text-[11px] text-text-dim">
                {entry.quality_score != null
                  ? `quality ${entry.quality_score}/5`
                  : ""}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-text-secondary">
              {sleepWindow(entry) && <span>{sleepWindow(entry)}</span>}
              {entry.nap_minutes != null && entry.nap_minutes > 0 && (
                <span>nap {entry.nap_minutes}m</span>
              )}
            </div>
            {entry.notes && (
              <p className="mt-1 text-[11px] italic text-text-dim">
                {entry.notes}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
