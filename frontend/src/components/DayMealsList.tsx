import { useState, type ReactNode } from "react";
import {
  useCreateNutritionSkip,
  useDeleteNutritionLog,
  usePatchNutritionLog,
} from "../hooks/useFitnessMutations";
import {
  SECTION_ORDER,
  bucketMealsBySection,
  sectionSubtotalKcal,
  type SectionKey,
} from "../lib/mealSections";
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

const MANDATORY_SECTIONS: ReadonlyArray<"breakfast" | "lunch" | "dinner"> = [
  "breakfast",
  "lunch",
  "dinner",
];

const SECTION_LABELS: Record<SectionKey, string> = {
  breakfast: "Breakfast",
  lunch: "Lunch",
  dinner: "Dinner",
  snack: "Snack",
};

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

  const buckets = bucketMealsBySection(meals);

  return (
    <section>
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h2 className="text-xs uppercase tracking-wide text-text-dim">
          {heading}
        </h2>
        {headerControl}
      </div>
      <div className="space-y-4">
        {SECTION_ORDER.map((key) => {
          const items = buckets[key];
          const isMandatory = (MANDATORY_SECTIONS as ReadonlyArray<string>).includes(key);
          const hasSkipped = items.some((m) => m.is_skipped);
          const showMissingSlot = isMandatory && items.length === 0;
          const showSnackEmptyCaption = key === "snack" && items.length === 0;
          return (
            <MealSection
              key={key}
              sectionKey={key}
              label={SECTION_LABELS[key]}
              items={items}
              missingSlot={
                showMissingSlot
                  ? { mealType: key as "breakfast" | "lunch" | "dinner", date: selected }
                  : undefined
              }
              emptyCaption={showSnackEmptyCaption ? "No snacks logged" : undefined}
              hideSubtotal={hasSkipped && items.length === 1}
              openId={openId}
              setOpenId={setOpenId}
              editingId={editingId}
              setEditingId={setEditingId}
            />
          );
        })}
      </div>
    </section>
  );
}

interface MealSectionProps {
  sectionKey: SectionKey;
  label: string;
  items: NutritionLogWithIngredients[];
  missingSlot?: { mealType: "breakfast" | "lunch" | "dinner"; date: string };
  emptyCaption?: string;
  hideSubtotal: boolean;
  openId: string | null;
  setOpenId: (id: string | null) => void;
  editingId: string | null;
  setEditingId: (id: string | null) => void;
}

function MealSection({
  sectionKey,
  label,
  items,
  missingSlot,
  emptyCaption,
  hideSubtotal,
  openId,
  setOpenId,
  editingId,
  setEditingId,
}: MealSectionProps) {
  const subtotal = hideSubtotal ? null : sectionSubtotalKcal(items);
  return (
    <section
      role="region"
      aria-label={label}
      data-section={sectionKey}
    >
      <div className="flex items-baseline justify-between mb-1">
        <h3 className="text-xs uppercase tracking-wide text-text-dim">
          {label}
        </h3>
        {subtotal !== null && (
          <span className="text-xs text-text-muted">{subtotal} kcal</span>
        )}
      </div>
      <ul className="space-y-1">
        {items.map((m) =>
          m.is_skipped ? (
            <SkippedRow key={m.id} meal={m} />
          ) : (
            <MealRow
              key={m.id}
              meal={m}
              isOpen={openId === m.id}
              isEditing={editingId === m.id}
              onToggle={() => setOpenId(openId === m.id ? null : m.id)}
              onStartEdit={() => setEditingId(m.id)}
              onCloseEdit={() => setEditingId(null)}
            />
          ),
        )}
        {missingSlot && (
          <MissingMealSlot
            mealType={missingSlot.mealType}
            date={missingSlot.date}
          />
        )}
        {emptyCaption && items.length === 0 && (
          <li className="text-sm italic text-text-dim px-3 py-2">
            {emptyCaption}
          </li>
        )}
      </ul>
    </section>
  );
}

function SkippedRow({ meal }: { meal: NutritionLogWithIngredients }) {
  return (
    <li className="border border-border-subtle rounded-md px-3 py-2 flex justify-between items-baseline text-sm">
      <span className="text-text-dim italic">
        {capitalize(meal.meal_type)} — skipped
      </span>
      <UndoSkipButton mealId={meal.id} />
    </li>
  );
}

interface MealRowProps {
  meal: NutritionLogWithIngredients;
  isOpen: boolean;
  isEditing: boolean;
  onToggle: () => void;
  onStartEdit: () => void;
  onCloseEdit: () => void;
}

function MealRow({
  meal,
  isOpen,
  isEditing,
  onToggle,
  onStartEdit,
  onCloseEdit,
}: MealRowProps) {
  return (
    <li className="border border-border-subtle rounded-md">
      <button
        onClick={onToggle}
        className="w-full flex justify-between items-baseline px-3 py-2 text-sm hover:bg-bg-chip"
      >
        <span className="text-text-primary">
          {meal.meal_name ?? meal.meal_type}
          {meal.consumed_at_time ? ` · ${meal.consumed_at_time}` : ""}
        </span>
        <span className="text-text-muted">
          {meal.total_kcal ?? "—"} kcal
        </span>
      </button>
      {isOpen && (
        <div className="px-3 pb-2">
          <ul className="text-xs text-text-secondary">
            {meal.ingredients.map((ing, i) => (
              <li key={i} className="flex justify-between">
                <span>
                  {ing.qty}
                  {ing.unit === "g" || ing.unit === "ml"
                    ? ing.unit
                    : ` ${ing.unit}`}{" "}
                  <span>{ing.name}</span>
                </span>
                <span className="text-text-muted">{ing.kcal} kcal</span>
              </li>
            ))}
          </ul>
          {isEditing ? (
            <MealEditForm meal={meal} onClose={onCloseEdit} />
          ) : (
            <div className="flex gap-3 mt-2 pt-2 border-t border-border-subtle text-xs">
              <button
                type="button"
                onClick={onStartEdit}
                className="text-text-muted hover:text-text-primary"
              >
                Edit
              </button>
              <DeleteMealButton mealId={meal.id} />
            </div>
          )}
        </div>
      )}
    </li>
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
