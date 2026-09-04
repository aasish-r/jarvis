import type { HealthConnectRail, HealthTimelineItem } from "../types/health";

function nearestContext(items: HealthTimelineItem[], rail: HealthConnectRail) {
  const dates = [...rail.recorded, ...(rail.estimate ? [rail.estimate] : [])];
  const item = items[0];
  if (!item || !dates.length) return null;
  const day = item.start_date;
  const nearest = dates.reduce((best, period) => Math.abs(Date.parse(`${period.start_date}T12:00:00`) - Date.parse(`${day}T12:00:00`)) < Math.abs(Date.parse(`${best.start_date}T12:00:00`) - Date.parse(`${day}T12:00:00`)) ? period : best);
  const end = nearest.end_date ?? nearest.start_date;
  if (day >= nearest.start_date && day <= end) return null;
  const diff = Math.round(Math.abs(Date.parse(`${day}T12:00:00`) - Date.parse(`${day < nearest.start_date ? nearest.start_date : end}T12:00:00`)) / 86_400_000);
  return `${diff} days ${day < nearest.start_date ? "before" : "after"} ${rail.estimate === nearest ? "estimated" : "recorded"} period`;
}

export function HealthCycleRail({ rail, items, isError }: { rail?: HealthConnectRail; items: HealthTimelineItem[]; isError: boolean }) {
  if (isError) return <aside className="border-t border-border-subtle pt-4 lg:border-l lg:border-t-0 lg:pl-5"><h2 className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">Cycle context</h2><p className="mt-3 text-sm text-text-muted">Cycle context could not be refreshed. Try again later.</p></aside>;
  if (!rail) return null;
  const distance = nearestContext(items, rail);
  return <aside className="border-t border-border-subtle pt-4 lg:border-l lg:border-t-0 lg:pl-5"><h2 className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">Cycle context</h2>{!rail.recorded.length && !rail.estimate ? <p className="mt-3 text-sm text-text-muted">Connect Health Connect for cycle context.</p> : <div className="mt-4 space-y-4 text-sm text-text-secondary">{rail.recorded.map((period) => <div key={period.start_date} className="border-l-2 border-accent-red pl-3"><p>Recorded {period.start_date}{period.end_date ? ` – ${period.end_date}` : ""}</p></div>)}{rail.estimate && <div className="border-l-2 border-dashed border-accent-red pl-3"><p>{rail.estimate.end_date ? `Estimated ${rail.estimate.start_date} – ${rail.estimate.end_date}` : `Expected start ${rail.estimate.start_date}`}</p><p className="mt-1 text-text-muted">Estimated from recorded history</p>{rail.estimate.late_days > 0 && <p className="mt-1 text-text-muted">Estimated start passed by {rail.estimate.late_days} days</p>}</div>}{distance && <p className="border-l-2 border-accent-gold pl-3 text-text-muted">{distance}</p>}</div>}</aside>;
}
