import { useState } from "react";
import { HealthProfileSelector } from "../components/HealthProfileSelector";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthApi } from "../hooks/useHealthApi";
import { useHealthIssues } from "../hooks/useHealthIssues";
import type { HealthDomain } from "../types/health";
import { HealthIssueCard } from "./HealthIssueCard";
import { HealthQuickLog } from "./HealthQuickLog";

export function HealthIssuesTab({ domain }: { domain: HealthDomain }) {
  const { profile, role, canAdd, canManageBriefs } = useHealthProfile();
  const api = useHealthApi();
  const shared = role !== "owner";
  const profileUserId = api.profileUserId;
  const [date_from, setFrom] = useState("");
  const [date_to, setTo] = useState("");
  const [category, setCategory] = useState("All");
  const [history, setHistory] = useState<"open" | "resolved">("open");
  const { issues, loading, isError, refetch } = useHealthIssues(
    domain,
    {
      ...(date_from && { date_from }),
      ...(date_to && { date_to }),
      ...(history === "resolved" && { status: history }),
    },
    true,
  );
  const categories = [
    ...new Set(issues.map((issue) => issue.primary_category).filter(Boolean)),
  ];
  const visibleIssues =
    category === "All"
      ? issues
      : issues.filter((issue) => issue.primary_category === category);

  return (
    <div className="max-w-2xl space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          {shared && profile && (
            <p className="text-xs font-medium uppercase tracking-label text-text-muted">
              {profile.name}’s health
            </p>
          )}
          <h2 className="font-serif text-xl text-text-primary">
            {shared && profile
              ? `Add an observation for ${profile.name}`
              : `${domain === "physical" ? "Physical" : "Mental"} concerns`}
          </h2>
        </div>
        <HealthProfileSelector />
      </div>
      {canAdd && (
        <HealthQuickLog domain={domain} onSaved={() => void refetch()} />
      )}
      <section className="rounded-lg border border-border-subtle bg-bg-card p-4 space-y-3">
        <div className="flex flex-wrap gap-2">
          <label className="text-xs font-medium text-text-muted">
            From
            <input
              aria-label="From"
              type="date"
              value={date_from}
              onChange={(e) => setFrom(e.target.value)}
              className="mt-1 block w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-text-primary outline-none focus:border-accent-gold"
            />
          </label>
          <label className="text-xs font-medium text-text-muted">
            To
            <input
              aria-label="To"
              type="date"
              value={date_to}
              onChange={(e) => setTo(e.target.value)}
              className="mt-1 block w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-text-primary outline-none focus:border-accent-gold"
            />
          </label>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {["All", ...categories].map((item) => (
            <button
              type="button"
              key={item}
              aria-pressed={category === item}
              onClick={() => setCategory(item)}
              className={
                category === item
                  ? "rounded-md bg-accent-gold px-2.5 py-1 text-xs font-medium text-text-primary"
                  : "rounded-md border border-border-default px-2.5 py-1 text-xs text-text-secondary hover:border-accent-gold"
              }
            >
              {item}
            </button>
          ))}
        </div>
        <div className="flex gap-3 text-sm">
          <a
            href={`#${history === "open" ? "resolved" : "open"}`}
            onClick={(event) => {
              event.preventDefault();
              setCategory("All");
              setHistory(history === "open" ? "resolved" : "open");
            }}
            className="text-text-secondary underline underline-offset-2 hover:text-text-primary"
          >
            {history === "open" ? "Resolved concerns" : "Open concerns"}
          </a>
          {canManageBriefs && (
            <a
              href={`/health/visit-brief?domain=${domain}${profileUserId ? `&profile=${profileUserId}` : ""}`}
              className="text-text-secondary underline underline-offset-2 hover:text-text-primary"
            >
              Prepare visit brief
            </a>
          )}
        </div>
      </section>
      {loading ? (
        <p className="text-sm text-text-muted">Loading…</p>
      ) : isError ? (
        <p className="text-sm text-text-muted">
          Couldn&apos;t load issues.{" "}
          <button
            type="button"
            onClick={() => void refetch()}
            className="underline underline-offset-2 hover:text-text-primary"
          >
            Retry
          </button>
        </p>
      ) : visibleIssues.length ? (
        visibleIssues.map((issue) => (
          <HealthIssueCard
            key={issue.id}
            issue={issue}
            onChanged={() => void refetch()}
          />
        ))
      ) : (
        <p className="text-sm text-text-muted">
          {shared && profile
            ? `No concerns recorded for ${profile.name} in this range.`
            : "No issues in this range."}
        </p>
      )}
    </div>
  );
}
