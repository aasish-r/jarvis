import { useState } from "react";
import { Link } from "react-router-dom";
import { HealthProfileSelector } from "../components/HealthProfileSelector";
import { HealthQuickLog } from "../components/HealthQuickLog";
import { PeriodTab } from "../components/PeriodTab";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthTimeline } from "../hooks/useHealthTimeline";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type { HealthDomain, HealthOccurrenceTimelineItem, HealthTimelineItem } from "../types/health";

function isOccurrence(item: HealthTimelineItem): item is HealthOccurrenceTimelineItem {
  return item.item_type === "occurrence";
}

function weekStart(today: string) {
  const date = new Date(`${today}T12:00:00`);
  date.setDate(date.getDate() - 6);
  return formatLocalDate(date);
}

function sameDayNote(items: HealthTimelineItem[]) {
  const occurrences = items.filter(isOccurrence);
  for (let index = 0; index < occurrences.length; index += 1) {
    for (const other of occurrences.slice(index + 1)) {
      const item = occurrences[index];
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
  const { profile, role, canAdd, canAddPeriod, canManageBriefs, canViewPeriod } = useHealthProfile();
  const canLogConcern = canAdd ?? role === "owner";
  const canRecordPeriod = canAddPeriod ?? role === "owner";
  const canSeePeriod = canViewPeriod ?? role === "owner";
  const canPrepareBrief = canManageBriefs ?? role === "owner";
  const shared = role !== "owner";
  const today = todayLocalIso();
  const [dateFrom, setDateFrom] = useState(() => weekStart(today));
  const [dateTo, setDateTo] = useState(today);
  const [domain, setDomain] = useState<HealthDomain | "all">("all");
  const [archive, setArchive] = useState(false);
  const [editor, setEditor] = useState<"period" | "concern" | null>(null);
  const profileUserId = shared ? profile?.user_id : undefined;
  const { items, loading, isError, refetch } = useHealthTimeline({ date_from: dateFrom, date_to: dateTo, status: archive ? "resolved" : "open" }, profileUserId);
  const visibleItems = items.filter((item) => {
    if (item.item_type === "period") return canSeePeriod;
    return item.issue_status === (archive ? "resolved" : "open") && (domain === "all" || item.domain === domain);
  });
  const overlap = sameDayNote(visibleItems);

  return (
    <div className="max-w-3xl space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-border-subtle pb-4">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-text-muted">Wholistic Health View</p>
          <div className="mt-1 flex items-center gap-2">
            <h1 className="font-serif text-2xl text-text-primary">{profile && shared ? `${profile.name}’s health record` : "Your health record"}</h1>
            {role === "owner" && <Link to="/health/access" aria-label="Manage health access" title="Manage sharing" className="rounded-full p-1 text-text-secondary hover:bg-bg-chip hover:text-text-primary"><svg aria-hidden="true" viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8"><circle cx="9" cy="8" r="3" /><path d="M3.5 20c.5-3.4 2.3-5 5.5-5s5 1.6 5.5 5" /><path d="M15.5 5.5a2.5 2.5 0 0 1 0 5M17 15c2.2.2 3.4 1.8 3.7 5" /></svg></Link>}
          </div>
          <p className="mt-1 text-sm text-text-muted">Physical, mental, and cycle events in one factual timeline.</p>
        </div>
        <div className="flex items-center gap-2">
          <HealthProfileSelector />
          {canRecordPeriod && <button type="button" onClick={() => setEditor(editor === "period" ? null : "period")} className="rounded-full border border-border-subtle px-3 py-1.5 text-sm text-text-secondary hover:bg-bg-chip">Record period</button>}
          {canLogConcern && <button type="button" onClick={() => setEditor(editor === "concern" ? null : "concern")} className="rounded-full bg-surface-strong px-3 py-1.5 text-sm text-text-primary">+ Log concern</button>}
        </div>
      </header>

      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border-subtle pb-3">
        <div className="flex flex-wrap items-center gap-2 text-sm"><span className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">Show</span>{(["all", "physical", "mental"] as const).map((value) => <button key={value} type="button" aria-pressed={domain === value} onClick={() => setDomain(value)} className={domain === value ? "rounded-full bg-surface-strong px-3 py-1.5 text-text-primary" : "rounded-full border border-border-subtle px-3 py-1.5 text-text-muted"}>{value[0].toUpperCase() + value.slice(1)}</button>)}</div>
        <div className="flex flex-wrap items-end gap-2 text-xs font-medium text-text-muted"><span className="uppercase tracking-[0.14em]">Date range</span><label>From<input aria-label="From" type="date" value={dateFrom} max={dateTo} onChange={(event) => setDateFrom(event.currentTarget.value)} className="ml-1 rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm font-normal text-text-primary" /></label><label>To<input aria-label="To" type="date" value={dateTo} min={dateFrom} max={today} onChange={(event) => setDateTo(event.currentTarget.value)} className="ml-1 rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm font-normal text-text-primary" /></label></div>
      </div>

      {editor === "period" && <section><div className="mb-3 flex items-center justify-between"><h2 className="font-serif text-lg text-text-primary">Record a period</h2><button type="button" onClick={() => setEditor(null)} className="text-sm text-text-secondary underline">Close</button></div><PeriodTab /></section>}
      {editor === "concern" && <ConcernEditor onSaved={() => { setEditor(null); void refetch?.(); }} />}

      {loading ? <p className="text-sm text-text-muted">Loading…</p> : isError ? <section className="rounded-2xl border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">Couldn’t load your health timeline. Please try again.</section> : visibleItems.length ? <section className="space-y-3 border-l-2 border-accent-gold pl-4">{overlap && <p className="rounded-lg border border-border-subtle bg-bg-card px-4 py-3 text-sm text-text-secondary">{overlap}</p>}{visibleItems.map((item) => isOccurrence(item) ? <article key={item.occurrence_id} className="rounded-2xl border border-border-subtle bg-bg-card p-4"><div className="flex items-start justify-between gap-3"><div><p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">{item.domain === "physical" ? "Physical" : "Mental"}</p><h2 className="mt-1 font-serif text-lg text-text-primary">{item.issue_name}</h2><p className="mt-1 text-sm text-text-secondary">{item.start_date}{item.end_date ? ` – ${item.end_date}` : ""}{item.severity != null ? ` · severity ${item.severity}` : ""} · {item.issue_status} concern</p>{item.cycle_timing && <div className="mt-3 rounded-lg bg-bg-chip px-3 py-2 text-sm text-text-secondary"><strong>Cycle at onset</strong><br />{item.cycle_timing}</div>}{item.recorded_by && <p className="mt-1 text-xs text-text-muted">Added by {item.recorded_by.name}</p>}</div></div>{item.context && <p className="mt-3 text-sm text-text-secondary">{item.context}</p>}</article> : <article key={item.period_id} className="rounded-2xl border border-accent-red/30 bg-accent-red/5 p-4"><p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">Period</p><p className="mt-1 text-sm text-text-secondary">{item.start_date}{item.end_date ? ` – ${item.end_date}` : ""}{item.flow_summary ? ` · ${item.flow_summary}` : ""}</p>{item.recorded_by && <p className="mt-1 text-xs text-text-muted">Added by {item.recorded_by.name}</p>}</article>)}</section> : <section className="rounded-2xl border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">No records in this range. Use the Log concern action above to add one.</section>}

      <section className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4"><div><h2 className="font-serif text-lg text-text-primary">Archive</h2><p className="text-sm text-text-muted">Resolved concerns remain available here; period spans stay on the timeline.</p></div><a href="#archive" onClick={(event) => { event.preventDefault(); setArchive((current) => !current); }} className="text-sm font-medium text-text-secondary underline underline-offset-2 hover:text-text-primary">{archive ? "View active timeline" : "View archive"}</a></section>
      {canPrepareBrief && <Link to={`/health/visit-brief?domain=combined${shared && profile ? `&profile=${profile.user_id}` : ""}`} className="text-sm text-text-secondary underline underline-offset-2 hover:text-text-primary">Prepare a visit brief</Link>}
    </div>
  );
}

function ConcernEditor({ onSaved }: { onSaved: () => void }) {
  const [domain, setDomain] = useState<HealthDomain>();
  if (!domain) return <section className="rounded-2xl border border-border-subtle bg-bg-card p-4"><h2 className="font-serif text-lg text-text-primary">Log a concern</h2><div className="mt-3 flex gap-2"><button type="button" onClick={() => setDomain("physical")} className="rounded-full border border-border-subtle px-3 py-1.5 text-sm">Physical</button><button type="button" onClick={() => setDomain("mental")} className="rounded-full border border-border-subtle px-3 py-1.5 text-sm">Mental</button></div></section>;
  return <HealthQuickLog domain={domain} onSaved={onSaved} />;
}
