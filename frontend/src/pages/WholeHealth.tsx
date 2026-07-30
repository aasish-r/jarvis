import { useState } from "react";
import { Link } from "react-router-dom";
import { useHealthTimeline } from "../hooks/useHealthTimeline";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type { HealthTimelineItem } from "../types/health";

function weekStart(today: string) {
  const date = new Date(`${today}T12:00:00`);
  date.setDate(date.getDate() - 6);
  return formatLocalDate(date);
}

function sameDayNote(items: HealthTimelineItem[]) {
  const byDate = new Map<string, HealthTimelineItem[]>();
  for (const item of items) byDate.set(item.start_date, [...(byDate.get(item.start_date) ?? []), item]);
  const overlap = [...byDate.entries()].find(([, rows]) => new Set(rows.map((row) => row.domain)).size > 1);
  return overlap ? `${overlap[1].map((row) => row.issue_name).join(" and ")} were recorded on the same day.` : null;
}

export function WholeHealth() {
  const today = todayLocalIso();
  const [dateFrom, setDateFrom] = useState(() => weekStart(today));
  const [dateTo, setDateTo] = useState(today);
  const { items, loading, isError } = useHealthTimeline({ date_from: dateFrom, date_to: dateTo });
  const overlap = sameDayNote(items);

  return (
    <div className="max-w-3xl space-y-5">
      <header className="border-b border-border-subtle pb-3">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-text-muted">Whole Health</p>
        <h1 className="mt-2 font-serif text-2xl text-text-primary">Your recorded week</h1>
        <p className="mt-1 text-sm text-text-muted">A factual view of your physical and mental health records.</p>
      </header>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            <label className="text-xs font-medium text-text-muted">From<input aria-label="From" type="date" value={dateFrom} max={dateTo} onChange={(event) => setDateFrom(event.currentTarget.value)} className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-text-primary" /></label>
            <label className="text-xs font-medium text-text-muted">To<input aria-label="To" type="date" value={dateTo} min={dateFrom} max={today} onChange={(event) => setDateTo(event.currentTarget.value)} className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-text-primary" /></label>
          </div>
          <Link to="/health/visit-brief?domain=combined" className="text-xs font-medium text-text-secondary underline underline-offset-2 hover:text-text-primary">Prepare a visit brief</Link>
        </div>
      </section>

      {loading ? <p className="text-sm text-text-muted">Loading…</p> : isError ? <section className="rounded-2xl border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">Couldn't load your health timeline. Please try again.</section> : items.length ? <section className="space-y-3">{overlap && <p className="rounded-lg border border-border-subtle bg-bg-card px-4 py-3 text-sm text-text-secondary">{overlap}</p>}{items.map((item) => <article key={item.occurrence_id} className="rounded-2xl border border-border-subtle bg-bg-card p-4"><div className="flex items-start justify-between gap-3"><div><p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">{item.domain === "physical" ? "Physical" : "Mental"}</p><h2 className="mt-1 font-serif text-lg text-text-primary">{item.issue_name}</h2><p className="mt-1 text-sm text-text-secondary">{item.start_date}{item.end_date ? ` – ${item.end_date}` : ""}{item.severity != null ? ` · severity ${item.severity}` : ""}</p></div><span className="text-xs text-text-muted">{item.issue_status}</span></div>{item.context && <p className="mt-3 text-sm text-text-secondary">{item.context}</p>}</article>)}</section> : <section className="rounded-2xl border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">No records in this range. Log physical concerns in <Link to="/fitness?tab=issues" className="underline underline-offset-2 hover:text-text-primary">Fitness</Link> or mental concerns in <Link to="/mental-health?tab=issues" className="underline underline-offset-2 hover:text-text-primary">Mental Health</Link>.</section>}
    </div>
  );
}
