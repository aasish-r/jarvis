import { useState } from "react";
import { Link } from "react-router-dom";
import { HealthProfileSelector } from "../components/HealthProfileSelector";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthTimeline } from "../hooks/useHealthTimeline";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type { HealthOccurrenceTimelineItem, HealthTimelineItem } from "../types/health";

function isOccurrence(item: HealthTimelineItem): item is HealthOccurrenceTimelineItem {
  return item.item_type !== "period";
}

function weekStart(today: string) {
  const date = new Date(`${today}T12:00:00`);
  date.setDate(date.getDate() - 6);
  return formatLocalDate(date);
}

function sameDayNote(items: HealthTimelineItem[]) {
  for (let index = 0; index < items.length; index += 1) {
    for (const other of items.slice(index + 1)) {
      const item = items[index];
      if (!isOccurrence(item) || !isOccurrence(other)) continue;
      if (item.domain === other.domain) continue;
      const overlapDate = item.start_date > other.start_date ? item.start_date : other.start_date;
      const itemEnd = item.end_date ?? item.start_date;
      const otherEnd = other.end_date ?? other.start_date;
      if (overlapDate <= itemEnd && overlapDate <= otherEnd) return `${item.issue_name} and ${other.issue_name} were recorded on the same day (${overlapDate}).`;
    }
  }
  return null;
}

export function WholeHealth() {
  const { profile, role, canManageBriefs } = useHealthProfile();
  const shared = role !== "owner";
  const today = todayLocalIso();
  const [dateFrom, setDateFrom] = useState(() => weekStart(today));
  const [dateTo, setDateTo] = useState(today);
  const { items, loading, isError } = useHealthTimeline({ date_from: dateFrom, date_to: dateTo }, shared ? profile?.user_id : undefined);
  const overlap = sameDayNote(items);
  const cycleTiming = items.find(isOccurrence)?.cycle_timing;

  return (
    <div className="max-w-3xl space-y-5">
      <header className="border-b border-border-subtle pb-3">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-text-muted">{profile ? `${profile.name}’s health` : "Wholistic Health View"}</p>
        <h1 className="mt-2 font-serif text-2xl text-text-primary">{shared && profile ? `${profile.name}’s recorded week` : "Your recorded week"}</h1>
        <p className="mt-1 text-sm text-text-muted">A factual view of {shared && profile ? `${profile.name}’s` : "your"} physical and mental health records.</p>
      </header>

      <section className="rounded-2xl border border-border-subtle bg-bg-card p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            <label className="text-xs font-medium text-text-muted">From<input aria-label="From" type="date" value={dateFrom} max={dateTo} onChange={(event) => setDateFrom(event.currentTarget.value)} className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-text-primary" /></label>
            <label className="text-xs font-medium text-text-muted">To<input aria-label="To" type="date" value={dateTo} min={dateFrom} max={today} onChange={(event) => setDateTo(event.currentTarget.value)} className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-text-primary" /></label>
          </div>
          <div className="flex items-end gap-3"><HealthProfileSelector /><div className="flex flex-col gap-2">{canManageBriefs && <Link to={`/health/visit-brief?domain=combined${shared && profile ? `&profile=${profile.user_id}` : ""}`} className="text-xs font-medium text-text-secondary underline underline-offset-2 hover:text-text-primary">Prepare a visit brief</Link>}{role === "owner" && <Link to="/health/access" className="text-xs font-medium text-text-secondary underline underline-offset-2 hover:text-text-primary">Manage access</Link>}</div></div>
        </div>
      </section>

      {!shared && cycleTiming && <section className="rounded-2xl border border-border-subtle bg-bg-card p-4"><p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">Cycle timing</p><h2 className="mt-1 font-serif text-lg text-text-primary">{cycleTiming}</h2><p className="mt-1 text-sm text-text-muted">Recorded period dates and estimates are shown as context for your own records.</p></section>}

      {loading ? <p className="text-sm text-text-muted">Loading…</p> : isError ? <section className="rounded-2xl border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">Couldn't load your health timeline. Please try again.</section> : items.length ? <section className="space-y-3">{overlap && <p className="rounded-lg border border-border-subtle bg-bg-card px-4 py-3 text-sm text-text-secondary">{overlap}</p>}{items.map((item) => isOccurrence(item) ? <article key={item.occurrence_id} className="rounded-2xl border border-border-subtle bg-bg-card p-4"><div className="flex items-start justify-between gap-3"><div><p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">{item.domain === "physical" ? "Physical" : "Mental"}</p><h2 className="mt-1 font-serif text-lg text-text-primary">{item.issue_name}</h2><p className="mt-1 text-sm text-text-secondary">{item.start_date}{item.end_date ? ` – ${item.end_date}` : ""}{item.severity != null ? ` · severity ${item.severity}` : ""}</p>{!shared && item.cycle_timing && <p className="mt-1 text-xs text-text-muted">{item.cycle_timing}</p>}{item.recorded_by && <p className="mt-1 text-xs text-text-muted">Added by {item.recorded_by.name}</p>}</div><span className="text-xs text-text-muted">{item.issue_status}</span></div>{item.context && <p className="mt-3 text-sm text-text-secondary">{item.context}</p>}</article> : <article key={item.period_id} className="rounded-2xl border border-border-subtle bg-bg-card p-4"><p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">Period</p><p className="mt-1 text-sm text-text-secondary">{item.start_date}{item.end_date ? ` – ${item.end_date}` : ""}{item.flow_summary ? ` · ${item.flow_summary}` : ""}</p></article>)}</section> : <section className="rounded-2xl border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">{shared && profile ? `${profile.name} has no records in this range.` : <>No records in this range. Log physical concerns in <Link to="/fitness?tab=issues" className="underline underline-offset-2 hover:text-text-primary">Physical</Link> or mental concerns in <Link to="/mental-health?tab=issues" className="underline underline-offset-2 hover:text-text-primary">Mental</Link>.</>}</section>}
    </div>
  );
}
