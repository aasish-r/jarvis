import { useState, type ReactNode } from "react";
import {
  useCreateNutritionSkip,
  useDeleteNutritionLog,
  usePatchNutritionLog,
} from "../hooks/useFitnessMutations";
import type { NutritionLogWithIngredients } from "../types/api";

interface Props {
  meals: NutritionLogWithIngredients[];
  /** ISO date (YYYY-MM-DD) shown by this list. Defaults to today. */
  selectedDate?: string;
  /** ISO date for "today". Used to label the heading. Defaults to today. */
  today?: string;
  /** Optional control rendered next to the heading (e.g. a date picker). */
  headerControl?: ReactNode;
}

const MAIN_MEALS: Array<"breakfast" | "lunch" | "dinner"> = [
  "breakfast",
  "lunch",
  "dinner",
];

function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function formatRelativeOrShort(selected: string, today: string): string {
  if (selected === today) return "Today's meals";
  const yesterday = new Date(today + "T12:00:00");
  yesterday.setDate(yesterday.getDate() - 1);
  const yesterdayIso = yesterday.toISOString().slice(0, 10);
  if (selected === yesterdayIso) return "Meals · Yesterday";
  const d = new Date(selected + "T12:00:00");
  const label = d.toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
  return `Meals · ${label}`;
}

function formatEmptyDate(selected: string, today: string): string {
  if (selected === today) return "today";
  const yesterday = new Date(today + "T12:00:00");
  yesterday.setDate(yesterday.getDate() - 1);
  const yesterdayIso = yesterday.toISOString().slice(0, 10);
  if (selected === yesterdayIso) return "yesterday";
  const d = new Date(selected + "T12:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function DayMealsList({
  meals,
  selectedDate,
  today,
  headerControl,
}: Props) {
  const [openId, setOpenId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const todayResolved = today ?? todayIso();
  const selected = selectedDate ?? todayResolved;
  const heading = formatRelativeOrShort(selected, todayResolved);
  const emptyLabel = formatEmptyDate(selected, todayResolved);

  const tracked = new Set(meals.map((m) => m.meal_type));
  const missingSlots = MAIN_MEALS.filter((mt) => !tracked.has(mt));
  const hasContent = meals.length > 0 || missingSlots.length > 0;

  return (
    <section>
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          {heading}
        </h2>
        {headerControl}
      </div>
      {!hasContent ? (
        <p className="italic text-sm text-text-dim py-4">
          {selected === todayResolved
            ? "Meals show up here."
            : `No meals logged on ${emptyLabel}.`}
        </p>
      ) : (
        <ul className="space-y-1">
          {meals.map((m) => {
            if (m.is_skipped) {
              return (
                <li
                  key={m.id}
                  className="border border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm"
                >
                  <span className="text-text-dim italic">
                    {capitalize(m.meal_type)} — skipped
                  </span>
                  <UndoSkipButton mealId={m.id} />
                </li>
              );
            }
            const isOpen = openId === m.id;
            const isEditing = editingId === m.id;
            return (
              <li key={m.id} className="border border-border-subtle rounded-md">
                <button
                  onClick={() => setOpenId(isOpen ? null : m.id)}
                  className="w-full flex justify-between items-baseline px-3 py-2 text-sm hover:bg-bg-chip"
                >
                  <span className="text-text-primary">
                    {m.meal_name ?? m.meal_type}
                    {m.consumed_at_time ? ` · ${m.consumed_at_time}` : ""}
                  </span>
                  <span className="text-text-muted">
                    {m.total_kcal ?? "—"} kcal
                  </span>
                </button>
                {isOpen && (
                  <div className="px-3 pb-2">
                    <ul className="text-xs text-text-secondary">
                      {m.ingredients.map((ing, i) => (
                        <li key={i} className="flex justify-between">
                          <span>
                            {ing.qty}
                            {ing.unit === "g" || ing.unit === "ml"
                              ? ing.unit
                              : ` ${ing.unit}`}{" "}
                            <span>{ing.name}</span>
                          </span>
                          <span className="text-text-muted">
                            {ing.kcal} kcal
                          </span>
                        </li>
                      ))}
                    </ul>
                    {isEditing ? (
                      <MealEditForm
                        meal={m}
                        onClose={() => setEditingId(null)}
                      />
                    ) : (
                      <div className="flex gap-3 mt-2 pt-2 border-t border-border-subtle text-xs">
                        <button
                          type="button"
                          onClick={() => setEditingId(m.id)}
                          className="text-text-muted hover:text-text-primary"
                        >
                          Edit
                        </button>
                        <DeleteMealButton mealId={m.id} />
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
          {missingSlots.map((mt) => (
            <MissingMealSlot key={mt} mealType={mt} date={selected} />
          ))}
        </ul>
      )}
    </section>
  );
}

function MissingMealSlot({
  mealType,
  date,
}: {
  mealType: "breakfast" | "lunch" | "dinner";
  date: string;
}) {
  const skip = useCreateNutritionSkip();
  return (
    <li className="border border-dashed border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm">
      <span className="text-text-dim italic">
        {capitalize(mealType)} — not tracked
      </span>
      <span className="flex gap-3 text-xs">
        <button
          type="button"
          onClick={() => skip.mutate({ date, meal_type: mealType })}
          disabled={skip.isPending}
          className="text-text-muted hover:text-text-primary disabled:opacity-50"
        >
          {skip.isPending ? "Skipping…" : "Skip"}
        </button>
      </span>
    </li>
  );
}

function UndoSkipButton({ mealId }: { mealId: string }) {
  const del = useDeleteNutritionLog();
  return (
    <button
      type="button"
      onClick={() => del.mutate(mealId)}
      disabled={del.isPending}
      className="text-text-muted hover:text-accent-red text-xs disabled:opacity-50"
      aria-label="Undo skip"
    >
      ×
    </button>
  );
}

function MealEditForm({
  meal,
  onClose,
}: {
  meal: NutritionLogWithIngredients;
  onClose: () => void;
}) {
  const patch = usePatchNutritionLog();
  const [name, setName] = useState(meal.meal_name ?? "");
  const [kcal, setKcal] = useState(
    meal.total_kcal === null ? "" : String(meal.total_kcal),
  );
  const [time, setTime] = useState(meal.consumed_at_time ?? "");
  const [cheat, setCheat] = useState(meal.is_cheat_meal);

  const submit = async () => {
    const trimmedKcal = kcal.trim();
    const parsedKcal =
      trimmedKcal === "" ? null : Number.parseFloat(trimmedKcal);
    if (parsedKcal !== null && Number.isNaN(parsedKcal)) return;
    await patch.mutateAsync({
      id: meal.id,
      body: {
        meal_name: name.trim() === "" ? null : name.trim(),
        total_kcal: parsedKcal,
        consumed_at_time: time.trim() === "" ? null : time,
        is_cheat_meal: cheat,
      },
    });
    onClose();
  };

  return (
    <div className="mt-2 pt-2 border-t border-border-subtle space-y-2 text-xs">
      <div className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Meal name"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Calories</span>
          <input
            value={kcal}
            onChange={(e) => setKcal(e.target.value)}
            inputMode="decimal"
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Calories"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-text-dim">Time</span>
          <input
            type="time"
            value={time}
            onChange={(e) => setTime(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Consumed at time"
          />
        </label>
        <label className="flex items-end gap-2">
          <input
            type="checkbox"
            checked={cheat}
            onChange={(e) => setCheat(e.target.checked)}
          />
          <span className="text-text-dim">Cheat meal</span>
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
          className="text-text-primary hover:text-accent-gold disabled:opacity-50"
        >
          {patch.isPending ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}

function DeleteMealButton({ mealId }: { mealId: string }) {
  const del = useDeleteNutritionLog();
  const [confirming, setConfirming] = useState(false);
  if (confirming) {
    return (
      <span className="flex gap-2 items-center">
        <span className="text-text-muted">Delete this meal?</span>
        <button
          type="button"
          onClick={() => del.mutate(mealId)}
          disabled={del.isPending}
          className="text-accent-red hover:underline disabled:opacity-50"
        >
          {del.isPending ? "Deleting…" : "Yes"}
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
      className="text-text-muted hover:text-accent-red ml-auto"
    >
      Delete
    </button>
  );
}
