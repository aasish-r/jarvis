import { type QuotaLog } from "../../hooks/useQuotas";
import { type BoardEvidence } from "../../types/whiteboard";
import { type QuotaCard } from "../../types/tasks";
import { Button, Text } from "../../ui";

/**
 * One derived quota note in TODAY. A quota is a cadence, not a task: this is
 * deliberately not a `WhiteboardCard` — no checkbox, no drag, no rank and no zone
 * count — just the week's progress and the one "Log it" gesture. The board read
 * only sends quotas whose week is unmet, so the note leaves the board by itself
 * once the target is reached.
 */
export function QuotaNote({
  quota,
  onLog,
  logging,
}: {
  quota: QuotaCard;
  onLog?: (seriesId: string) => void;
  logging?: boolean;
}) {
  return (
    <article
      data-testid="board-quota-card"
      aria-label={`Quota ${quota.title}`}
      className="rounded-md border border-accent-gold-soft/60 bg-note-butter/40 px-3 py-2"
    >
      <div className="flex items-baseline justify-between gap-2">
        <Text variant="body" className="min-w-0 truncate font-medium">
          {quota.title}
        </Text>
        <span aria-label="Quota cadence" className="shrink-0">
          <Text variant="micro">{quota.cadence_label}</Text>
        </span>
      </div>
      <div className="mt-1 flex items-center justify-between gap-2">
        <Text variant="muted" data-testid="board-quota-progress">
          {quota.progress_label}
        </Text>
        {onLog ? (
          <Button
            variant="gold-outline"
            size="sm"
            loading={logging}
            onClick={() => onLog(quota.series_id)}
          >
            Log it
          </Button>
        ) : null}
      </div>
    </article>
  );
}

/**
 * Today's quota notes above the task cards. The list is ordered by the read
 * (oldest anchor first) and carries the shared failure line for a log that did
 * not land, so the gesture has somewhere quiet to say so.
 */
export function QuotaNotes({
  quotas,
  quotaLog,
  onLog,
}: {
  quotas: QuotaCard[];
  quotaLog?: QuotaLog;
  onLog?: (seriesId: string) => void;
}) {
  if (quotas.length === 0 && !quotaLog?.error) return null;
  return (
    <div className="flex flex-col gap-2">
      {quotas.map((quota) => (
        <QuotaNote
          key={quota.series_id}
          quota={quota}
          onLog={onLog}
          logging={quotaLog?.loggingSeriesId === quota.series_id}
        />
      ))}
      {quotaLog?.error ? (
        <Text variant="label" role="alert" className="text-accent-red">
          {quotaLog.error}
        </Text>
      ) : null}
    </div>
  );
}

/**
 * The quiet evidence lines for series that lost days: `Meditate · Missed · 2`
 * and `Meditate · owed · 1`. Muted text, no red, no count-as-score: the product
 * witnesses the days, it does not grade them (ADR-0038).
 */
export function EvidenceNotes({ evidence }: { evidence: BoardEvidence[] }) {
  if (evidence.length === 0) return null;
  return (
    <div className="flex flex-col gap-1" data-testid="board-evidence">
      {evidence.map((entry) => (
        <Text
          key={entry.series_id}
          variant="label"
          data-testid={`board-evidence-${entry.series_id}`}
        >
          {entry.title}
          {entry.missed > 0 ? ` · Missed · ${entry.missed}` : ""}
          {entry.owed > 0 ? ` · owed · ${entry.owed}` : ""}
        </Text>
      ))}
    </div>
  );
}
