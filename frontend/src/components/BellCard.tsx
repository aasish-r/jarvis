import type { Suggestion } from "../types/api";
import { InlineEdit } from "./InlineEdit";

interface Props {
  suggestion: Suggestion;
  expanded: boolean;
  onToggleExpand: () => void;
  onApprove: () => void;
  onDismiss: () => void;
  onEdit: (bodyText: string) => void;
}

export function BellCard({
  suggestion,
  expanded,
  onToggleExpand,
  onApprove,
  onDismiss,
  onEdit,
}: Props) {
  const isHighPriority =
    typeof suggestion.parsed_data["priority"] === "number" &&
    (suggestion.parsed_data["priority"] as number) >= 4;

  const timeAgo = formatTimeAgo(suggestion.created_at);
  const detailsId = `bell-details-${suggestion.id}`;

  return (
    <div
      className={`px-4 py-3 border-b border-border-subtle ${
        isHighPriority ? "border-l-[3px] border-l-accent-red" : ""
      }`}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === "Enter") onApprove();
        if (e.key === "Escape") onDismiss();
      }}
      role="article"
      aria-label={`${suggestion.type}: ${suggestion.body_text}`}
    >
      <button
        type="button"
        onClick={onToggleExpand}
        aria-expanded={expanded}
        aria-controls={detailsId}
        aria-label={expanded ? "Hide details" : "Show details"}
        className="flex items-center gap-2 mb-1 w-full text-left hover:text-text-primary"
      >
        <span className="text-[9px] uppercase tracking-[0.1em] text-text-dim font-sans">
          {suggestion.type}
        </span>
        {isHighPriority && (
          <span className="text-[9px] uppercase tracking-[0.1em] text-accent-red font-medium">
            High priority
          </span>
        )}
        {suggestion.input_source_id && (
          <span className="text-[9px] text-text-dim">· from journal</span>
        )}
        <span className="text-[9px] text-text-dim">· {timeAgo}</span>
        <span
          aria-hidden="true"
          className="ml-auto text-[10px] text-text-dim"
        >
          {expanded ? "▾" : "▸"}
        </span>
      </button>

      <div className="mb-2">
        <InlineEdit
          value={suggestion.body_text}
          onSave={onEdit}
          className="text-sm text-text-primary"
        />
      </div>

      {suggestion.goal_name && (
        <p className="text-[11px] text-accent-gold mb-2">
          ↳ linked to {suggestion.goal_name}
        </p>
      )}

      {expanded && (
        <div
          id={detailsId}
          className="mb-3 p-3 bg-bg-page rounded border border-border-subtle"
        >
          <SuggestionDetails
            type={suggestion.type}
            parsedData={suggestion.parsed_data}
          />
        </div>
      )}

      <div className="flex items-center gap-2">
        <button
          onClick={onApprove}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active"
        >
          ✓ Approve
        </button>
        <button
          onClick={onDismiss}
          className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
        >
          ✕
        </button>
      </div>
    </div>
  );
}

function formatTimeAgo(isoDate: string): string {
  const diff = Date.now() - new Date(isoDate).getTime();
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

const FIELD_LABELS: Record<string, string> = {
  // task
  priority: "Priority",
  estimated_minutes: "Estimate",
  effort_level: "Effort level",
  effort_category: "Effort category",
  due_date: "Due date",
  scheduled_date: "Scheduled date",
  scheduled_time: "Scheduled time",
  goal_id: "Goal id",
  ai_reasoning: "AI reasoning",
  title: "Title",
  description: "Description",
  // fitness
  log_type: "Log type",
  exercise_name: "Exercise name",
  duration_minutes: "Duration (min)",
  value: "Value",
  unit: "Unit",
  is_pr: "Personal record",
  body_weight_kg: "Body weight (kg)",
  notes: "Notes",
  // nutrition
  meal_type: "Meal type",
  calories: "Calories",
  water_ml: "Water (ml)",
  is_cheat_meal: "Cheat meal",
  // sleep
  bed_time: "Bed time",
  wake_time: "Wake time",
  quality_score: "Quality score",
  nap_minutes: "Nap (min)",
  // mental
  session_type: "Session type",
  mood_score: "Mood score",
};

function humanizeKey(key: string): string {
  return FIELD_LABELS[key] ?? key.replace(/_/g, " ");
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "true" : "false";
  return String(v);
}

interface DetailsProps {
  type: string;
  parsedData: Record<string, unknown>;
}

function SuggestionDetails({ type, parsedData }: DetailsProps) {
  if (type === "task") return <TaskDetails parsedData={parsedData} />;
  return <GenericDetails parsedData={parsedData} />;
}

function TaskDetails({ parsedData }: { parsedData: Record<string, unknown> }) {
  const priority = parsedData["priority"];
  const estimate = parsedData["estimated_minutes"];
  const level = parsedData["effort_level"];
  const category = parsedData["effort_category"];
  const dueDate = parsedData["due_date"];
  const scheduledDate = parsedData["scheduled_date"];
  const scheduledTime = parsedData["scheduled_time"];
  const reasoning = parsedData["ai_reasoning"];

  const effortDisplay =
    level && category ? `${String(level)} · ${String(category)}` : "—";
  const estimateDisplay =
    typeof estimate === "number" ? `~${estimate}m` : "—";
  const priorityDisplay =
    typeof priority === "number" ? `P${priority}` : "—";
  const scheduledDisplay = scheduledDate
    ? scheduledTime
      ? `${String(scheduledDate)} ${String(scheduledTime)}`
      : String(scheduledDate)
    : "—";

  return (
    <>
      <div className="grid grid-cols-2 gap-3 text-xs">
        <Field label="Priority" value={priorityDisplay} />
        <Field label="Estimate" value={estimateDisplay} />
        <Field label="Effort" value={effortDisplay} />
        <Field label="Due date" value={dueDate ? String(dueDate) : "—"} />
        <Field label="Scheduled" value={scheduledDisplay} />
      </div>
      {typeof reasoning === "string" && reasoning.length > 0 && (
        <div className="mt-3">
          <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-1">
            AI Reasoning
          </span>
          <p className="text-xs text-text-secondary italic">{reasoning}</p>
        </div>
      )}
    </>
  );
}

function GenericDetails({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  const entries = Object.entries(parsedData);
  if (entries.length === 0) {
    return <p className="text-xs italic text-text-dim">No details.</p>;
  }
  return (
    <div className="grid grid-cols-2 gap-3 text-xs">
      {entries.map(([k, v]) => (
        <Field key={k} label={humanizeKey(k)} value={formatValue(v)} />
      ))}
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <span className="text-text-dim block mb-1">{label}</span>
      <span className="text-text-primary">{value}</span>
    </div>
  );
}
