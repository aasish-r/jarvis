import { useEffect, useState } from "react";
import { listMergeCandidates, mergeHealthIssue, reverseHealthIssueMerge } from "../api/health";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { type HealthIssueSummary, type HealthMerge, type HealthMergeCandidate } from "../types/health";

export function HealthMergeDialog({ issue, onClose, onChanged }: { issue: HealthIssueSummary; onClose: () => void; onChanged: () => void }) {
  const { profile, role } = useHealthProfile();
  const profileUserId = role === "owner" ? undefined : profile?.user_id;
  const showExcerpts = role === "owner";
  const [candidates, setCandidates] = useState<HealthMergeCandidate[]>([]);
  const [destination, setDestination] = useState("");
  const [name, setName] = useState(issue.display_name);
  const [category, setCategory] = useState(issue.primary_category);
  const [merge, setMerge] = useState<HealthMerge>();

  useEffect(() => { void (profileUserId ? listMergeCandidates(issue.id, {}, profileUserId) : listMergeCandidates(issue.id)).then((items) => setCandidates(items.filter((item) => item.domain === issue.domain))); }, [issue.id, issue.domain, profileUserId]);
  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return <div role="dialog" aria-modal="true" aria-label="Merge health issues" className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="max-h-full w-full max-w-md space-y-4 overflow-y-auto rounded-lg border border-border-default bg-bg-card p-5 shadow-floating">
      <div className="flex items-center justify-between border-b border-border-subtle pb-3"><h2 className="font-serif text-lg text-text-primary">Merge issue</h2><button type="button" onClick={onClose} className="rounded px-1.5 py-0.5 text-text-dim hover:text-text-primary" aria-label="Close merge dialog">×</button></div>
      <div className="space-y-2">{candidates.map((item) => <label key={item.id} className="block cursor-pointer rounded-md border border-border-default bg-bg-page p-3 text-sm text-text-secondary"><input type="radio" name="destination" value={item.id} checked={destination === item.id} onChange={() => setDestination(item.id)} className="mr-2 accent-accent-gold" />{item.display_name} · {item.primary_category} · first {item.first_reported_date ?? "not recorded"} · latest {item.latest_reported_date ?? "not recorded"} · {item.reported_day_count} reported days {showExcerpts && item.recent_excerpts.map((excerpt) => <span key={excerpt} className="mt-1 block text-xs text-text-muted">{excerpt}</span>)}</label>)}</div>
      <label className="block text-xs font-medium text-text-muted">Canonical name<input aria-label="Canonical name" value={name} onChange={(e) => setName(e.target.value)} className="mt-1 w-full rounded border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold" /></label>
      <label className="block text-xs font-medium text-text-muted">Category<input aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)} className="mt-1 w-full rounded border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold" /></label>
      <p className="text-xs text-text-muted">All occurrences remain preserved under the canonical issue.</p>
      <div className="flex justify-end gap-2"><button type="button" onClick={onClose} className="rounded-md px-3 py-2 text-sm text-text-secondary hover:text-text-primary">Close</button>{merge ? <button type="button" onClick={async () => { if (profileUserId) await reverseHealthIssueMerge(merge.id, profileUserId); else await reverseHealthIssueMerge(merge.id); onChanged(); }} className="rounded-md border border-border-default px-3 py-2 text-sm text-text-primary">Reverse merge</button> : <button type="button" disabled={!destination || !name.trim()} onClick={async () => { const payload = { destination_issue_id: destination, canonical_name: name.trim(), primary_category: category }; setMerge(profileUserId ? await mergeHealthIssue(issue.id, payload, profileUserId) : await mergeHealthIssue(issue.id, payload)); onChanged(); }} className="rounded-md bg-bg-button-primary px-3 py-2 text-sm text-text-oncard-dark disabled:opacity-50">Merge issues</button>}</div>
    </div>
  </div>;
}
