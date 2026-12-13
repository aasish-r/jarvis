import { useState } from "react";
import { findExactHealthIssue } from "../api/health";
import { useConfirmHealthSuggestion } from "../hooks/useSuggestions";
import type { Suggestion } from "../types/api";
import type { HealthDomain, HealthSuggestion } from "../types/health";

type Props = {
  suggestion: Suggestion;
  onDismiss: () => void;
  onConfirmed?: () => void;
};
type Values = HealthSuggestion & { domain: HealthDomain };
const keys = [
  "duration_text",
  "severity",
  "body_area",
  "impact",
  "accompanying",
  "user_context",
  "things_tried",
  "reported_response",
  "note",
] as const;

function valuesFor(suggestion: Suggestion): Values {
  const data = suggestion.parsed_data;
  return {
    domain: suggestion.type === "mental_health_issue" ? "mental" : "physical",
    issue_name: stringOrUndefined(data.issue_name),
    category: stringOrUndefined(data.category),
    start_date: stringOrNull(data.start_date),
    end_date: stringOrNull(data.end_date),
    duration_text: stringOrNull(data.duration_text),
    severity: typeof data.severity === "number" ? data.severity : null,
    body_area: stringOrNull(data.body_area),
    impact: stringOrNull(data.impact),
    accompanying: stringOrNull(data.accompanying),
    user_context: stringOrNull(data.user_context),
    things_tried: stringOrNull(data.things_tried),
    reported_response: stringOrNull(data.reported_response),
    note: stringOrNull(data.note),
    source_excerpt: stringOrNull(data.source_excerpt),
  };
}

function stringOrNull(value: unknown) {
  return typeof value === "string" && value ? value : null;
}

function stringOrUndefined(value: unknown) {
  return typeof value === "string" && value ? value : undefined;
}

function missing(label: string, value: unknown) {
  return value === null || value === undefined || value === ""
    ? `${label} not stated`
    : String(value);
}

export function HealthSuggestionCard({
  suggestion,
  onDismiss,
  onConfirmed,
}: Props) {
  const [values, setValues] = useState(() => valuesFor(suggestion));
  const [editing, setEditing] = useState(false);
  const [matches, setMatches] = useState<
    { id: string; display_name: string }[]
  >([]);
  const [issueId, setIssueId] = useState<string>();
  const [error, setError] = useState<string>();
  const confirm = useConfirmHealthSuggestion();
  const domain = values.domain;
  const editFieldsId = `health-suggestion-fields-${suggestion.id}`;
  const change = <K extends keyof Values>(key: K, value: Values[K]) =>
    setValues((current) => ({ ...current, [key]: value }));

  async function showMatches() {
    setMatches(await findExactHealthIssue(domain, values.issue_name ?? ""));
  }

  async function submit() {
    setError(undefined);
    try {
      const payload = {
        ...values,
        issue_id: issueId,
        issue_name: issueId ? undefined : values.issue_name,
      };
      delete payload.source_excerpt;
      await confirm(suggestion.id, payload);
      onConfirmed?.();
    } catch {
      setError("Couldn’t confirm suggestion");
    }
  }

  return (
    <article
      className="space-y-3 border-b border-border-subtle px-4 py-4"
      aria-label={`Review health suggestion: ${suggestion.body_text}`}
    >
      <blockquote className="border-l-2 border-accent-umber bg-bg-page px-3 py-2 text-sm leading-relaxed text-text-primary">
        {values.source_excerpt ?? "Journal excerpt not stated"}
      </blockquote>
      <p className="text-xs text-text-secondary">
        <span className="font-medium text-text-primary">
          {values.issue_name || "Issue not stated"}
        </span>{" "}
        · <span>{values.category || "Category not stated"}</span>
      </p>
      <div className="space-y-1 text-xs leading-relaxed text-text-muted">
        <p>
          {values.start_date
            ? values.end_date && values.end_date !== values.start_date
              ? `${values.start_date} – ${values.end_date}`
              : values.start_date
            : "Date not stated"}
        </p>
        <p>
          {missing(
            "Severity",
            values.severity === null ? null : `${values.severity}/10`,
          )}
        </p>
        <p>{missing("Duration", values.duration_text)}</p>
        <p>{missing("Context", values.user_context)}</p>
        {values.body_area && <p>Body area: {values.body_area}</p>}
        {values.impact && <p>Impact: {values.impact}</p>}
        {values.accompanying && <p>Related details: {values.accompanying}</p>}
        {values.things_tried && <p>Tried: {values.things_tried}</p>}
        {values.reported_response && (
          <p>Response: {values.reported_response}</p>
        )}
        {values.note && <p>Notes: {values.note}</p>}
      </div>
      {editing && (
        <div
          id={editFieldsId}
          className="grid gap-3 rounded-lg border border-border-default bg-bg-card p-3 text-xs sm:grid-cols-2"
        >
          <label className="space-y-1 text-text-muted">
            Issue name
            <input
              aria-label="Issue name"
              value={values.issue_name ?? ""}
              onChange={(event) =>
                change("issue_name", event.target.value || undefined)
              }
              className="block w-full rounded-md border border-border-default bg-bg-page px-2.5 py-1.5 text-text-primary outline-none focus:border-accent-umber"
            />
          </label>
          <label className="space-y-1 text-text-muted">
            Category
            <input
              aria-label="Category"
              value={values.category ?? ""}
              onChange={(event) =>
                change("category", event.target.value || undefined)
              }
              className="block w-full rounded-md border border-border-default bg-bg-page px-2.5 py-1.5 text-text-primary outline-none focus:border-accent-umber"
            />
          </label>
          <label className="space-y-1 text-text-muted">
            Start date
            <input
              aria-label="Start date"
              type="date"
              value={values.start_date ?? ""}
              onChange={(event) =>
                change("start_date", event.target.value || null)
              }
              className="block w-full rounded-md border border-border-default bg-bg-page px-2.5 py-1.5 text-text-primary outline-none focus:border-accent-umber"
            />
          </label>
          <label className="space-y-1 text-text-muted">
            End date
            <input
              aria-label="End date"
              type="date"
              value={values.end_date ?? ""}
              onChange={(event) =>
                change("end_date", event.target.value || null)
              }
              className="block w-full rounded-md border border-border-default bg-bg-page px-2.5 py-1.5 text-text-primary outline-none focus:border-accent-umber"
            />
          </label>
          <label className="space-y-1 text-text-muted">
            Severity
            <input
              aria-label="Severity"
              type="number"
              min="1"
              max="10"
              value={values.severity ?? ""}
              onChange={(event) =>
                change(
                  "severity",
                  event.target.value ? Number(event.target.value) : null,
                )
              }
              className="block w-full rounded-md border border-border-default bg-bg-page px-2.5 py-1.5 text-text-primary outline-none focus:border-accent-umber"
            />
          </label>
          {keys
            .filter((key) => key !== "severity")
            .map((key) => (
              <label key={key} className="space-y-1 text-text-muted">
                {key.replaceAll("_", " ")}
                <input
                  aria-label={key.replaceAll("_", " ")}
                  value={values[key] ?? ""}
                  onChange={(event) => change(key, event.target.value || null)}
                  className="block w-full rounded-md border border-border-default bg-bg-page px-2.5 py-1.5 text-text-primary outline-none focus:border-accent-umber"
                />
              </label>
            ))}
        </div>
      )}
      {matches.length > 0 && (
        <div className="space-y-1">
          {matches.map((match) => (
            <button
              type="button"
              key={match.id}
              onClick={() => {
                setIssueId(match.id);
                setMatches([]);
              }}
              className="block rounded-md border border-border-default px-2.5 py-1.5 text-left text-xs text-text-secondary hover:bg-bg-chip"
            >
              Use existing: {match.display_name}
            </button>
          ))}
        </div>
      )}
      {error && (
        <p role="alert" className="text-xs text-accent-red">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <button
          type="button"
          onClick={() => void submit()}
          className="rounded-md bg-bg-button-primary px-3 py-1.5 text-xs font-medium text-text-oncard-dark hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active"
        >
          Confirm
        </button>
        <button
          type="button"
          onClick={() => setEditing((open) => !open)}
          aria-expanded={editing}
          aria-controls={editFieldsId}
          className="text-xs text-text-muted hover:text-text-primary"
        >
          Edit details
        </button>
        <button
          type="button"
          onClick={() => void showMatches()}
          disabled={!values.issue_name}
          className="text-xs text-text-muted hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-50"
        >
          Merge with existing issue
        </button>
        <button
          type="button"
          onClick={onDismiss}
          className="text-xs text-text-muted hover:text-text-primary"
        >
          Dismiss
        </button>
      </div>
    </article>
  );
}
