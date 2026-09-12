import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { logGoalProgress } from "../api/goals";
import type { ProgressDay, ProgressFront } from "../types/progress";

interface Props {
  day: ProgressDay | null;
  fronts: ProgressFront[];
  goalId: string | null;
  onClose: () => void;
}

function getGoalEmoji(icon: string): string {
  switch (icon) {
    case "dumbbell":
      return "🏋️";
    case "briefcase":
      return "💼";
    case "wallet":
      return "💰";
    case "book":
      return "📚";
    case "flag":
      return "🎯";
    default:
      return "📌";
  }
}

export function ProgressSidePanel({ day, fronts, goalId, onClose }: Props) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Visual helper for day types
  const getDayTypeMeta = (type: ProgressDay["day_type"]) => {
    switch (type) {
      case "deep":
        return {
          label: "Deep Focus Day",
          bg: "bg-accent-gold-pale border-accent-gold/20",
          text: "text-accent-gold-dark",
          desc: "All metrics (evidence, plan integrity, and focus depth) were fully achieved. Outstanding consistency.",
        };
      case "build":
        return {
          label: "Build Day",
          bg: "bg-accent-gold-pale border-accent-gold/20",
          text: "text-accent-gold",
          desc: "Achieved goal evidence and plan integrity. Active progress towards your objectives.",
        };
      case "maintain":
        return {
          label: "Maintain Day",
          bg: "bg-bg-chip border-border-subtle",
          text: "text-text-muted",
          desc: "Goal evidence logged, but structured plans or focus blocks were thin or slipped.",
        };
      case "recover":
        return {
          label: "Recovery Day",
          bg: "bg-danger-bg border-accent-red/20",
          text: "text-accent-red",
          desc: "Active recovery or reset after a gap in consistency, or significant focus slippage.",
        };
      default:
        return {
          label: "Rest / No Goal Focus",
          bg: "bg-bg-chip border-border-subtle",
          text: "text-text-dim",
          desc: "No evidence logged or tasks completed towards this goal.",
        };
    }
  };

  const dayLabel = (dateStr: string) => {
    return new Date(`${dateStr}T00:00:00Z`).toLocaleDateString(undefined, {
      weekday: "long",
      month: "long",
      day: "numeric",
      year: "numeric",
      timeZone: "UTC",
    });
  };

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!note.trim() || !goalId || !day) return;

    setIsSubmitting(true);
    setError(null);
    try {
      await logGoalProgress(goalId, {
        note: note.trim(),
        date: day.date,
      });
      setNote("");
      // Invalidate queries to refresh the calendar
      queryClient.invalidateQueries({
        queryKey: ["progress", "transformation-calendar"],
      });
    } catch (err) {
      console.error(err);
      setError("Failed to log progress. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  }

  if (!day) {
    // Render the Guide / Legend mode
    return (
      <div className="rounded-lg border border-border-default bg-bg-card p-5 shadow-sm">
        <h2 className="font-serif text-lg font-normal text-text-primary mb-3">
          Progress Guide
        </h2>
        <p className="text-xs text-text-muted leading-relaxed mb-5">
          This panel explains the consistency metrics, daily goals, and color-coded indicators tracked on your progress calendar. Select any day to view its detailed timeline.
        </p>

        {/* Section: Fronts */}
        <div className="mb-6">
          <h3 className="text-tiny font-bold uppercase tracking-label text-text-dim mb-3">
            Active Sub-Goals (Fronts)
          </h3>
          {fronts.length === 0 ? (
            <p className="text-xs italic text-text-dim">No active fronts configured.</p>
          ) : (
            <div className="space-y-2">
              {fronts.map((front) => (
                <div
                  key={front.id}
                  className="flex items-center gap-3 rounded-lg border border-border-subtle bg-bg-chip/20 p-2"
                >
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-border-default bg-bg-card text-xs shadow-sm" title={front.name}>
                    {getGoalEmoji(front.icon)}
                  </span>
                  <span className="text-xs text-text-secondary font-medium">
                    {front.name}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Section: Day Types */}
        <div>
          <h3 className="text-tiny font-bold uppercase tracking-label text-text-dim mb-3">
            Day Consistency Types
          </h3>
          <div className="space-y-2">
            {(["deep", "build", "maintain", "recover"] as const).map((type) => {
              const meta = getDayTypeMeta(type);
              return (
                <div key={type} className="rounded-lg border border-border-subtle p-2">
                  <div className="flex items-center gap-2 mb-1">
                    <span
                      className={`rounded-full border px-2 py-0.5 text-micro uppercase tracking-wider font-semibold ${meta.bg} ${meta.text}`}
                    >
                      {type}
                    </span>
                    <span className="text-xs font-semibold text-text-secondary">
                      {meta.label}
                    </span>
                  </div>
                  <p className="text-label text-text-muted leading-snug">
                    {meta.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  // Render the Details mode (day is selected)
  const meta = getDayTypeMeta(day.day_type);
  const activeFronts = day.front_ids
    .map((id) => fronts.find((f) => f.id === id))
    .filter(Boolean) as ProgressFront[];

  return (
    <div className="rounded-lg border border-border-default bg-bg-card p-5 shadow-sm relative">
      {/* Header */}
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <p className="text-micro uppercase tracking-label text-text-dim mb-1 font-bold">
            Day Details
          </p>
          <h2 className="font-serif text-lg font-normal text-text-primary">
            {dayLabel(day.date)}
          </h2>
        </div>
        <button
          type="button"
          aria-label="Close day details"
          onClick={onClose}
          className="h-6 w-6 rounded-full border border-border-default flex items-center justify-center text-text-dim hover:text-text-primary hover:border-text-primary hover:bg-bg-chip/20 transition-all text-sm font-bold"
        >
          ×
        </button>
      </div>

      {/* Day Type Badge */}
      <div className={`rounded-lg border p-3.5 mb-5 ${meta.bg}`}>
        <div className="flex items-center gap-2 mb-1.5">
          <span
            className={`rounded-full border px-2 py-0.5 text-micro uppercase tracking-wider font-semibold bg-white ${meta.text}`}
          >
            {day.day_type ?? "rest"}
          </span>
          <h3 className={`text-sm font-bold ${meta.text}`}>{meta.label}</h3>
        </div>
        <p className="text-xs text-text-secondary leading-relaxed">
          {meta.desc}
        </p>
      </div>

      {/* Caption/Summary */}
      {day.caption && (
        <div className="mb-5 border-l-2 border-accent-gold pl-3 py-1">
          <p className="text-xs italic text-text-secondary leading-relaxed">
            &ldquo;{day.caption}&rdquo;
          </p>
        </div>
      )}

      {/* Active Fronts */}
      {activeFronts.length > 0 && (
        <div className="mb-5">
          <h4 className="text-tiny font-bold uppercase tracking-label text-text-dim mb-2.5">
            Active Areas Worked On
          </h4>
          <div className="flex flex-wrap gap-1.5">
            {activeFronts.map((front) => (
              <span
                key={front.id}
                className="inline-flex items-center gap-1.5 rounded-full border border-border-default bg-bg-chip px-2.5 py-0.5 text-xs text-text-secondary font-medium"
              >
                <span className="flex h-4 w-4 items-center justify-center rounded-full bg-white text-tiny">
                  {getGoalEmoji(front.icon)}
                </span>
                {front.name}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Wins */}
      {day.wins.length > 0 && (
        <div className="mb-5">
          <h4 className="text-tiny font-bold uppercase tracking-label text-text-dim mb-2.5">
            Logged Wins & Achievements
          </h4>
          <ul className="space-y-2">
            {day.wins.map((win, idx) => (
              <li key={idx} className="flex items-start gap-2 text-xs text-text-secondary">
                <span className="text-accent-gold font-bold select-none mt-0.5">✓</span>
                <span className="leading-relaxed">{win}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Challenges */}
      {day.challenge && (
        <div className="mb-5">
          <h4 className="text-tiny font-bold uppercase tracking-label text-text-dim mb-2.5">
            Focus Challenges
          </h4>
          <div className="rounded-lg border border-accent-red/20 bg-accent-red/5 p-3 flex items-start gap-2">
            <span className="text-xs mt-0.5 select-none">⚠️</span>
            <p className="text-xs text-accent-red font-medium leading-relaxed">
              {day.challenge}
            </p>
          </div>
        </div>
      )}

      {/* Quick-Log Form */}
      {goalId && (
        <form onSubmit={handleSubmit} className="mt-5 border-t border-border-default pt-4">
          <label htmlFor="quick-log-note" className="block text-tiny font-bold uppercase tracking-label text-text-dim mb-2">
            Quick-Log Progress
          </label>
          <textarea
            id="quick-log-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="What did you achieve towards this goal today?"
            className="w-full rounded-lg border border-border-default bg-bg-edit p-2.5 text-xs text-text-primary focus:border-accent-gold focus:outline-none placeholder-text-disabled"
            rows={2}
            disabled={isSubmitting}
          />
          {error && <p className="text-label text-accent-red mt-1">{error}</p>}
          <button
            type="submit"
            disabled={isSubmitting || !note.trim()}
            className="mt-2 w-full rounded-lg bg-bg-button-primary hover:bg-bg-button-primary-hover text-white text-xs font-semibold py-2 px-3 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isSubmitting ? "Logging..." : "Log Progress"}
          </button>
        </form>
      )}
    </div>
  );
}
