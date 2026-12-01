import { useState } from "react";
import { Link } from "react-router-dom";
import {
  HealthCycleRail,
  HealthCycleStrip,
} from "../components/HealthCycleRail";
import { HealthProfileSelector } from "../components/HealthProfileSelector";
import { HealthQuickLog } from "../components/HealthQuickLog";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthCycleRail } from "../hooks/useHealthCycleRail";
import { useHealthTimeline } from "../hooks/useHealthTimeline";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type {
  HealthDomain,
  HealthOccurrenceTimelineItem,
  HealthTimelineItem,
} from "../types/health";

function weekStart(today: string) {
  const date = new Date(`${today}T12:00:00`);
  date.setDate(date.getDate() - 6);
  return formatLocalDate(date);
}
function sameDayNote(items: HealthTimelineItem[]) {
  for (const [index, item] of items.entries())
    for (const other of items.slice(index + 1)) {
      if (item.domain === other.domain) continue;
      const overlapDate =
        item.start_date > other.start_date ? item.start_date : other.start_date;
      if (
        overlapDate <= (item.end_date ?? item.start_date) &&
        overlapDate <= (other.end_date ?? other.start_date)
      )
        return `${item.issue_name} and ${other.issue_name} were recorded on the same day (${overlapDate}).`;
    }
  return null;
}

export function WholeHealth() {
  const { profile, role, canAdd, canManageBriefs, canViewPeriod } =
    useHealthProfile();
  const shared = role !== "owner";
  const canLogConcern = canAdd ?? role === "owner";
  const canSeePeriod = canViewPeriod ?? role === "owner";
  const today = todayLocalIso();
  const [dateFrom, setDateFrom] = useState(() => weekStart(today));
  const [dateTo, setDateTo] = useState(today);
  const [domain, setDomain] = useState<HealthDomain | "all">("all");
  const [archive, setArchive] = useState(false);
  const [editor, setEditor] = useState(false);
  const { items, loading, isError, refetch } = useHealthTimeline({
    date_from: dateFrom,
    date_to: dateTo,
    status: archive ? "resolved" : "open",
  });
  const rail = useHealthCycleRail(dateFrom, dateTo, canSeePeriod);
  const visibleItems = items.filter(
    (item) =>
      item.issue_status === (archive ? "resolved" : "open") &&
      (domain === "all" || item.domain === domain),
  );
  return (
    <div className="@container max-w-6xl space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-border-subtle pb-4">
        <div>
          <p className="text-xs font-medium uppercase tracking-label text-text-muted">
            Wholistic Health View
          </p>
          <h1 className="mt-1 font-serif text-2xl text-text-primary">
            {profile && shared
              ? `${profile.name}’s health record`
              : "Your health record"}
          </h1>
          <p className="mt-1 text-sm text-text-muted">
            Physical and mental concerns, with cycle context kept alongside.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <HealthProfileSelector />
          {canLogConcern && (
            <button
              type="button"
              onClick={() => setEditor(!editor)}
              className="rounded-full bg-bg-chip px-3 py-1.5 text-sm text-text-primary"
            >
              + Log concern
            </button>
          )}
        </div>
      </header>
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border-subtle pb-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-xs font-medium uppercase tracking-label text-text-muted">
            Show
          </span>
          {(["all", "physical", "mental"] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={domain === value}
              onClick={() => setDomain(value)}
              className={
                domain === value
                  ? "rounded-full bg-bg-chip px-3 py-1.5 text-text-primary"
                  : "rounded-full border border-border-subtle px-3 py-1.5 text-text-muted"
              }
            >
              {value[0].toUpperCase() + value.slice(1)}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-end gap-2 text-xs font-medium text-text-muted">
          <span className="uppercase tracking-label">Date range</span>
          <label>
            From
            <input
              aria-label="From"
              type="date"
              value={dateFrom}
              max={dateTo}
              onChange={(event) => setDateFrom(event.currentTarget.value)}
              className="ml-1 rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm font-normal text-text-primary"
            />
          </label>
          <label>
            To
            <input
              aria-label="To"
              type="date"
              value={dateTo}
              min={dateFrom}
              max={today}
              onChange={(event) => setDateTo(event.currentTarget.value)}
              className="ml-1 rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm font-normal text-text-primary"
            />
          </label>
        </div>
      </div>
      {editor && (
        <ConcernEditor
          onSaved={() => {
            setEditor(false);
            void refetch?.();
          }}
        />
      )}
      {canSeePeriod && (
        <HealthCycleStrip
          rail={rail.rail}
          isError={rail.isError}
          dateFrom={dateFrom}
          dateTo={dateTo}
        />
      )}
      <div className="grid gap-6 @4xl:grid-cols-[minmax(0,1fr)_18rem]">
        <div>
          {loading ? (
            <p className="text-sm text-text-muted">Loading…</p>
          ) : isError ? (
            <section className="rounded-lg border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">
              Couldn’t load your health timeline. Please try again.
            </section>
          ) : visibleItems.length ? (
            <section className="space-y-3 border-l-2 border-accent-gold pl-4">
              {sameDayNote(visibleItems) && (
                <p className="rounded-lg border border-border-subtle bg-bg-card px-4 py-3 text-sm text-text-secondary">
                  {sameDayNote(visibleItems)}
                </p>
              )}
              {visibleItems.map((item) => (
                <ConcernCard key={item.occurrence_id} item={item} />
              ))}
            </section>
          ) : (
            <section className="rounded-lg border border-border-subtle bg-bg-card p-5 text-sm text-text-muted">
              No records in this range. Use the Log concern action above to add
              one.
            </section>
          )}
        </div>
        {canSeePeriod && (
          <HealthCycleRail
            rail={rail.rail}
            items={visibleItems}
            isError={rail.isError}
            dateFrom={dateFrom}
            dateTo={dateTo}
          />
        )}
      </div>
      <section className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
        <div>
          <h2 className="font-serif text-lg text-text-primary">Archive</h2>
          <p className="text-sm text-text-muted">
            Resolved concerns remain available here.
          </p>
        </div>
        <a
          href="#archive"
          onClick={(event) => {
            event.preventDefault();
            setArchive((current) => !current);
          }}
          className="text-sm font-medium text-text-secondary underline underline-offset-2 hover:text-text-primary"
        >
          {archive ? "View active timeline" : "View archive"}
        </a>
      </section>
      {(canManageBriefs ?? role === "owner") && (
        <Link
          to={`/health/visit-brief?domain=combined${shared && profile ? `&profile=${profile.user_id}` : ""}`}
          className="text-sm text-text-secondary underline underline-offset-2 hover:text-text-primary"
        >
          Prepare a visit brief
        </Link>
      )}
    </div>
  );
}

function ConcernCard({ item }: { item: HealthOccurrenceTimelineItem }) {
  return (
    <article className="rounded-lg border border-border-subtle bg-bg-card p-4">
      <p className="text-xs font-medium uppercase tracking-label text-text-muted">
        {item.domain === "physical" ? "Physical" : "Mental"}
      </p>
      <h2 className="mt-1 font-serif text-lg text-text-primary">
        {item.issue_name}
      </h2>
      <p className="mt-1 text-sm text-text-secondary">
        {item.start_date}
        {item.end_date ? ` – ${item.end_date}` : ""}
        {item.severity != null ? ` · severity ${item.severity}` : ""} ·{" "}
        {item.issue_status} concern
      </p>
      {item.recorded_by && (
        <p className="mt-1 text-xs text-text-muted">
          Added by {item.recorded_by.name}
        </p>
      )}
      {item.context && (
        <p className="mt-3 text-sm text-text-secondary">{item.context}</p>
      )}
    </article>
  );
}
function ConcernEditor({ onSaved }: { onSaved: () => void }) {
  const [domain, setDomain] = useState<HealthDomain>();
  return !domain ? (
    <section className="rounded-lg border border-border-subtle bg-bg-card p-4">
      <h2 className="font-serif text-lg text-text-primary">Log a concern</h2>
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={() => setDomain("physical")}
          className="rounded-full border border-border-subtle px-3 py-1.5 text-sm"
        >
          Physical
        </button>
        <button
          type="button"
          onClick={() => setDomain("mental")}
          className="rounded-full border border-border-subtle px-3 py-1.5 text-sm"
        >
          Mental
        </button>
      </div>
    </section>
  ) : (
    <HealthQuickLog domain={domain} onSaved={onSaved} />
  );
}
