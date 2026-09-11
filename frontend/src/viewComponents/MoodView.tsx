import type { ViewComponentProps } from "./registry";

export interface MoodLogEntry {
  id: string;
  date: string;
  session_type: string;
  mood_score?: number | null;
  energy_level?: number | null;
  duration_minutes?: number | null;
  flow_state?: boolean | null;
  emotional_notes?: string | null;
}

export interface MoodViewPayload extends Record<string, unknown> {
  logs: MoodLogEntry[];
}

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

function localDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

export function MoodView({ payload }: ViewComponentProps<MoodViewPayload>) {
  const logs = payload.logs ?? [];
  if (logs.length === 0) {
    return <p className="text-sm italic text-text-dim">No mood logged yet.</p>;
  }
  return (
    <section data-testid="mood-view" className="space-y-2">
      <h3 className="text-xs uppercase tracking-wide text-text-dim">Mood</h3>
      <ul className="space-y-2">
        {logs.map((entry) => (
          <li
            key={entry.id}
            className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
          >
            <div className="flex items-baseline justify-between gap-2">
              <p className="text-sm text-text-primary">
                {humanize(entry.session_type)}
              </p>
              {entry.mood_score != null && (
                <span className="text-[11px] text-text-dim">
                  mood {entry.mood_score}/10
                </span>
              )}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-text-secondary">
              <span>{localDate(entry.date)}</span>
              {entry.energy_level != null && (
                <span>energy {entry.energy_level}/10</span>
              )}
              {entry.duration_minutes != null && (
                <span>{entry.duration_minutes}m</span>
              )}
            </div>
            {entry.emotional_notes && (
              <p className="mt-1 text-[11px] italic text-text-dim">
                {entry.emotional_notes}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
