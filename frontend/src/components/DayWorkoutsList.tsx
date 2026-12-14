import { useState, type ReactNode } from "react";
import {
  useDeleteFitnessLog,
  usePatchFitnessLog,
} from "../hooks/useFitnessMutations";
import type { FitnessWorkoutItem } from "../types/fitness";

interface Props {
  workouts: FitnessWorkoutItem[];
  heading?: string;
  /** Optional control rendered next to the heading (e.g. step back a day). */
  headerControl?: ReactNode;
  /** No heading, no empty-state text, no section margin (the Health Day card, #581). */
  compact?: boolean;
}

export function DayWorkoutsList({
  workouts,
  heading = "Today's workouts",
  headerControl,
  compact = false,
}: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  if (compact && workouts.length === 0) return null;

  return (
    <section className={compact ? undefined : "mb-6"}>
      {compact ? null : (
        <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
          <h2 className="text-xs text-text-dim">{heading}</h2>
          {headerControl}
        </div>
      )}
      {workouts.length === 0 ? (
        <p className="italic text-sm text-text-dim py-4">
          Workouts show up here.
        </p>
      ) : (
        <ul className="space-y-1">
          {workouts.map((w) => {
            const label =
              w.exercise_name ?? w.log_type.replaceAll("_", " ") ?? "workout";
            const summary = [
              w.duration_minutes !== null ? `${w.duration_minutes} min` : null,
              w.calories_burned !== null
                ? `${Math.round(w.calories_burned)} kcal${
                    w.calorie_source === "user" ? "*" : ""
                  }`
                : null,
            ]
              .filter(Boolean)
              .join(" · ");
            const imported = w.source_kind === "health_connect";

            return (
              <li key={w.id} className="border border-border-subtle rounded-md">
                {editingId === w.id ? (
                  <WorkoutEditForm
                    workout={w}
                    onClose={() => setEditingId(null)}
                  />
                ) : (
                  <div className="flex justify-between items-baseline px-3 py-2 text-sm">
                    <span className="text-text-primary capitalize">
                      {label}
                      {imported && (
                        <span className="ml-2 text-xs normal-case text-text-muted">
                          {w.source_label ?? "Health Connect"}
                        </span>
                      )}
                    </span>
                    <span className="flex items-center gap-3">
                      <span className="text-text-muted">
                        {w.started_at
                          ? `${new Date(w.started_at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })} · `
                          : ""}
                        {summary || "—"}
                      </span>
                      {!imported && (
                        <button
                          type="button"
                          onClick={() => setEditingId(w.id)}
                          className="text-xs text-text-muted hover:text-text-primary"
                        >
                          Edit
                        </button>
                      )}
                      {!imported && <DeleteWorkoutButton workoutId={w.id} />}
                    </span>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function WorkoutEditForm({
  workout,
  onClose,
}: {
  workout: FitnessWorkoutItem;
  onClose: () => void;
}) {
  const patch = usePatchFitnessLog();
  const [name, setName] = useState(workout.exercise_name ?? "");
  const [duration, setDuration] = useState(
    workout.duration_minutes === null ? "" : String(workout.duration_minutes),
  );
  const [calories, setCalories] = useState(
    workout.calories_burned === null ? "" : String(workout.calories_burned),
  );
  const [notes, setNotes] = useState(workout.notes ?? "");

  const submit = async () => {
    const parsedDuration =
      duration.trim() === "" ? null : Number.parseInt(duration, 10);
    if (parsedDuration !== null && Number.isNaN(parsedDuration)) return;
    const parsedCalories =
      calories.trim() === "" ? null : Number.parseFloat(calories);
    if (parsedCalories !== null && Number.isNaN(parsedCalories)) return;

    const body: Parameters<typeof patch.mutateAsync>[0]["body"] = {
      exercise_name: name.trim() === "" ? null : name.trim(),
      duration_minutes: parsedDuration,
      notes: notes.trim() === "" ? null : notes.trim(),
    };
    // Only send calories_burned if the user actually changed it. Sending
    // any value flips calorie_source to "user", so we don't want to do that
    // on a no-op edit of just the name or notes.
    const originalCalories =
      workout.calories_burned === null ? "" : String(workout.calories_burned);
    if (calories.trim() !== originalCalories.trim()) {
      body.calories_burned = parsedCalories;
    }

    await patch.mutateAsync({ id: workout.id, body });
    onClose();
  };

  return (
    <div className="px-3 py-2 space-y-2 text-xs">
      <div className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Exercise</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Exercise name"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Duration (min)</span>
          <input
            value={duration}
            onChange={(e) => setDuration(e.target.value)}
            inputMode="numeric"
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Duration"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">
            Calories
            {workout.calorie_source && workout.calorie_source !== "user" && (
              <span className="text-xs italic text-text-dim ml-1">
                (estimated · {workout.calorie_source})
              </span>
            )}
          </span>
          <input
            value={calories}
            onChange={(e) => setCalories(e.target.value)}
            inputMode="decimal"
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Calories burned"
          />
        </label>
        <label className="flex flex-col gap-1 col-span-2">
          <span className="text-text-dim">Notes</span>
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Notes"
          />
        </label>
      </div>
      <div className="flex gap-2 justify-end">
        <button
          type="button"
          onClick={onClose}
          className="text-text-dim hover:text-text-primary"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={submit}
          disabled={patch.isPending}
          className="text-text-primary hover:text-accent-umber disabled:opacity-50"
        >
          {patch.isPending ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}

function DeleteWorkoutButton({ workoutId }: { workoutId: string }) {
  const del = useDeleteFitnessLog();
  const [confirming, setConfirming] = useState(false);
  if (confirming) {
    return (
      <span className="flex gap-2 items-center text-xs">
        <button
          type="button"
          onClick={() => del.mutate(workoutId)}
          disabled={del.isPending}
          className="text-accent-red hover:underline disabled:opacity-50"
        >
          {del.isPending ? "Deleting…" : "Confirm delete"}
        </button>
        <button
          type="button"
          onClick={() => setConfirming(false)}
          className="text-text-dim hover:text-text-primary"
        >
          Cancel
        </button>
      </span>
    );
  }
  return (
    <button
      type="button"
      onClick={() => setConfirming(true)}
      className="text-xs text-text-muted hover:text-accent-red"
    >
      Delete
    </button>
  );
}
