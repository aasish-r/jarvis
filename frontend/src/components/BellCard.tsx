import { Link } from "react-router-dom";
import {
  COACHING_CHECK_BACK,
  suggestionProvenance,
  suggestionTypeLabel,
} from "../lib/coachingBell";
import { suggestionRepeatLabel } from "../lib/suggestions";
import type { Suggestion } from "../types/api";
import { Chip, SectionLabel } from "../ui";
import { CaloriesChip } from "./CaloriesChip";

interface Props {
  suggestion: Suggestion;
  onOpen: () => void;
}

export function BellCard({ suggestion, onOpen }: Props) {
  const isHighPriority =
    typeof suggestion.parsed_data["priority"] === "number" &&
    (suggestion.parsed_data["priority"] as number) >= 4;
  // A check-back is the priority-bell item (#177's instant tier, bell-only), so
  // it keeps the same red edge as a high-priority extraction.
  const isPriority = isHighPriority || suggestion.type === COACHING_CHECK_BACK;
  const typeLabel = suggestionTypeLabel(suggestion.type);
  const provenance = suggestionProvenance(
    suggestion.type,
    suggestion.input_source_id,
  );

  const timeAgo = formatTimeAgo(suggestion.created_at);
  return (
    <button
      type="button"
      onClick={onOpen}
      className={`px-4 py-3 border-b border-border-subtle ${
        isPriority ? "border-l-[3px] border-l-accent-red" : ""
      } w-full text-left hover:bg-bg-page`}
      aria-label={`${typeLabel}: ${suggestion.body_text}`}
    >
      <div className="flex items-center gap-2">
        <SectionLabel as="span" className="font-sans">
          {typeLabel}
        </SectionLabel>
        {isHighPriority && (
          <SectionLabel as="span" className="text-accent-red">
            High priority
          </SectionLabel>
        )}
        {provenance && (
          <span className="text-micro text-text-dim">· {provenance}</span>
        )}
        <span className="text-micro text-text-dim">· {timeAgo}</span>
        <span aria-hidden="true" className="ml-auto text-tiny text-text-dim">
          ›
        </span>
      </div>

      <p className="mt-1 text-sm text-text-primary">{suggestion.body_text}</p>

      {suggestion.goal_name && (
        <p className="text-label text-accent-gold mb-2">
          ↳ linked to {suggestion.goal_name}
        </p>
      )}
    </button>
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
  suggestion: Suggestion;
}

export function SuggestionDetails({ suggestion }: DetailsProps) {
  const { type, parsed_data } = suggestion;
  if (type === "task") return <TaskDetails parsedData={parsed_data} />;
  if (type === "meal") return <MealDetails suggestion={suggestion} />;
  if (type === "learning") return <LearningDetails parsedData={parsed_data} />;
  if (type === "learning_evidence")
    return <LearningEvidenceDetails suggestion={suggestion} />;
  if (type === "weight") return <WeightDetails parsedData={parsed_data} />;
  if (type === "workout") return <WorkoutDetails parsedData={parsed_data} />;
  if (type === "fitness_milestone")
    return <FitnessMilestoneDetails parsedData={parsed_data} />;
  return <GenericDetails parsedData={parsed_data} />;
}

function MealDetails({ suggestion }: { suggestion: Suggestion }) {
  const parsed = suggestion.parsed_data;
  const ingredients = (parsed.ingredients ?? []) as Array<{
    name: string;
    qty: number;
    unit: string;
    kcal: number;
  }>;
  return (
    <div className="text-xs text-text-secondary space-y-1">
      <div className="font-medium">
        {(parsed.meal_name as string | null) ?? "Meal"} ·{" "}
        {(parsed.total_kcal as number | null) ?? "—"} kcal
      </div>
      <ul className="text-text-muted">
        {ingredients.map((ing, idx) => (
          <li key={idx}>
            {ing.qty}
            {ing.unit === "g" || ing.unit === "ml"
              ? ing.unit
              : ` ${ing.unit}`}{" "}
            {ing.name} — {ing.kcal} kcal
          </li>
        ))}
      </ul>
      <Link
        to={`/fitness?suggestion=${suggestion.id}`}
        className="inline-block text-accent-gold hover:underline"
      >
        Review on /fitness →
      </Link>
    </div>
  );
}

function WeightDetails({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  return (
    <div className="text-xs text-text-secondary">
      {(parsedData.weight_kg as number) ?? "—"} kg ·{" "}
      {(parsedData.date as string) ?? ""}
    </div>
  );
}

function WorkoutDetails({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  const cals = (parsedData.calories_burned as number | null) ?? null;
  const met = (parsedData.met_value as number | null) ?? null;
  const dur = (parsedData.duration_minutes as number | null) ?? null;
  const source =
    (parsedData.calorie_source as
      | "table"
      | "ai_cached"
      | "ai_fallback"
      | null) ?? null;
  return (
    <div className="text-xs text-text-secondary flex items-center gap-2">
      <span>
        {(parsedData.exercise_name as string) ?? "Workout"} · {dur ?? "—"} min
      </span>
      <CaloriesChip
        calories={cals}
        met={met}
        durationMinutes={dur}
        source={source}
      />
    </div>
  );
}

function LearningDetails({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  return (
    <div className="text-xs text-text-secondary space-y-2">
      <DetailLine label="Lesson" value={parsedData.lesson} />
      <DetailLine label="Trigger" value={parsedData.trigger_pattern} />
      <DetailLine label="Reframe" value={parsedData.reframe} />
      <DetailLine label="Reminder" value={parsedData.jarvis_reminder} />
    </div>
  );
}

/**
 * The evidence card names the lesson it references. The staged row stores only
 * `parsed_data.learning_id`, so the read attaches the learning's current title
 * (`suggestion.learning_title`); the id is a last-resort fallback only.
 */
function LearningEvidenceDetails({ suggestion }: { suggestion: Suggestion }) {
  const parsedData = suggestion.parsed_data;
  const learningValue =
    suggestion.learning_title ??
    (parsedData.learning_title as string | null | undefined) ??
    (parsedData.learning_name as string | null | undefined) ??
    (parsedData.learning_id as string | null | undefined);
  return (
    <div className="text-xs text-text-secondary space-y-2">
      <Chip size="sm">{formatValue(parsedData.polarity)}</Chip>
      <DetailLine label="Learning" value={learningValue} />
      <DetailLine label="Summary" value={parsedData.summary} />
      <DetailLine label="Quote" value={parsedData.quote} />
    </div>
  );
}

function FitnessMilestoneDetails({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  const category = parsedData.category;
  return (
    <div className="text-xs text-text-secondary">
      🎯 {(parsedData.title as string) ?? "Milestone"}
      {category != null && category !== "" && (
        <span className="text-text-muted"> · {String(category)}</span>
      )}
    </div>
  );
}

/**
 * The label for a journal-extracted task that looks like an existing one, or
 * null when the extraction carried no such reference.
 */
function similarTaskLabel(value: unknown): string | null {
  if (typeof value !== "object" || value === null) return null;
  if (!("title" in value) || typeof value.title !== "string") return null;
  // A repeating series whose next day is still ahead has no row to number yet.
  const ref = "reference_number" in value ? value.reference_number : null;
  return typeof ref === "number" ? `#${ref} ${value.title}` : value.title;
}

/**
 * The task suggestion's read-only provenance: the duplicate reference the
 * extraction carried and/or the extractor's reasoning. Shared by the review
 * Pane (below its editable form) and `TaskDetails` (the read-only details card).
 */
export function TaskProvenance({
  parsedData,
}: {
  parsedData: Record<string, unknown>;
}) {
  const reasoning = parsedData["ai_reasoning"];
  const similarTask = similarTaskLabel(parsedData["similar_task"]);
  if (!similarTask && (typeof reasoning !== "string" || !reasoning)) {
    return null;
  }
  return (
    <>
      {similarTask && (
        <p className="mt-3 text-tiny text-text-dim">
          Similar to existing task {similarTask}
        </p>
      )}
      {typeof reasoning === "string" && reasoning.length > 0 && (
        <div className="mt-3">
          <SectionLabel className="mb-1">AI Reasoning</SectionLabel>
          <p className="text-xs text-text-secondary italic">{reasoning}</p>
        </div>
      )}
    </>
  );
}

function TaskDetails({ parsedData }: { parsedData: Record<string, unknown> }) {
  const priority = parsedData["priority"];
  const estimate = parsedData["estimated_minutes"];
  const level = parsedData["effort_level"];
  const category = parsedData["effort_category"];
  const dueDate = parsedData["due_date"];
  const scheduledDate = parsedData["scheduled_date"];
  const scheduledTime = parsedData["scheduled_time"];
  const repeatLabel = suggestionRepeatLabel(parsedData);

  const effortDisplay =
    level && category ? `${String(level)} · ${String(category)}` : "—";
  const estimateDisplay = typeof estimate === "number" ? `~${estimate}m` : "—";
  const priorityDisplay = typeof priority === "number" ? `P${priority}` : "—";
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
        {repeatLabel && <Field label="Repeat" value={repeatLabel} />}
      </div>
      <TaskProvenance parsedData={parsedData} />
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

function DetailLine({ label, value }: { label: string; value: unknown }) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <p>
      <span className="text-text-dim">{label}: </span>
      {formatValue(value)}
    </p>
  );
}
