import { useState, type ReactNode } from "react";
import {
  useCreateNutritionSkip,
  useDeleteNutritionLog,
} from "../hooks/useFitnessMutations";
import { useMealEditor } from "../hooks/useMealEditor";
import {
  SECTION_ORDER,
  bucketMealsBySection,
  sectionSubtotalKcal,
  type SectionKey,
} from "../lib/mealSections";
import type { NutritionLogWithIngredients } from "../types/fitness";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import { IngredientEditor } from "./IngredientEditor";

interface Props {
  meals: NutritionLogWithIngredients[];
  /** ISO date (YYYY-MM-DD) shown by this list. Defaults to today. */
  selectedDate?: string;
  /** ISO date for "today". Used to label the heading. Defaults to today. */
  today?: string;
  /** Optional control rendered next to the heading (e.g. a date picker). */
  headerControl?: ReactNode;
  /**
   * One flat list of compact rows — no heading, no meal-type sections, no
   * "not tracked" slots, nothing to expand — each with its own Delete (and
   * Undo skip). The Health Day card uses it (#581).
   */
  compact?: boolean;
}

type MandatoryMealType = "breakfast" | "lunch" | "dinner";

function isMandatorySection(key: SectionKey): key is MandatoryMealType {
  return key === "breakfast" || key === "lunch" || key === "dinner";
}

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
  return todayLocalIso();
}

function formatRelativeOrShort(selected: string, today: string): string {
  if (selected === today) return "Today's meals";
  const yesterday = new Date(today + "T12:00:00");
  yesterday.setDate(yesterday.getDate() - 1);
  const yesterdayIso = formatLocalDate(yesterday);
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
  compact = false,
}: Props) {
  const [openId, setOpenId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const todayResolved = today ?? todayIso();
  const selected = selectedDate ?? todayResolved;
  const heading = formatRelativeOrShort(selected, todayResolved);

  const buckets = bucketMealsBySection(meals);

  if (compact) {
    if (meals.length === 0) return null;
    return (
      <ul data-testid="day-meals-list" className="space-y-1">
        {SECTION_ORDER.flatMap((key) => buckets[key]).map((m) =>
          m.is_skipped ? (
            <SkippedRow key={m.id} meal={m} />
          ) : (
            <li
              key={m.id}
              className="flex items-baseline justify-between gap-3 py-1 text-sm"
            >
              <span className="min-w-0 text-text-primary">
                {compactLabel(m)}
              </span>
              <span className="flex shrink-0 items-baseline gap-3">
                <span className="text-text-muted">
                  {m.total_kcal ?? "—"} kcal
                </span>
                <DeleteMealButton mealId={m.id} />
              </span>
            </li>
          ),
        )}
      </ul>
    );
  }

  return (
    <section data-testid="day-meals-list">
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h2 className="text-xs text-text-dim">{heading}</h2>
        {headerControl}
      </div>
      <div className="space-y-4">
        {SECTION_ORDER.map((key) => {
          const items = buckets[key];
          const hasSkipped = items.some((m) => m.is_skipped);
          const showSnackEmptyCaption = key === "snack" && items.length === 0;
          return (
            <MealSection
              key={key}
              sectionKey={key}
              label={SECTION_LABELS[key]}
              items={items}
              missingSlot={
                isMandatorySection(key) && items.length === 0
                  ? { mealType: key, date: selected }
                  : undefined
              }
              emptyCaption={
                showSnackEmptyCaption ? "No snacks logged" : undefined
              }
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
  missingSlot?: { mealType: MandatoryMealType; date: string };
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
    <section role="region" aria-label={label} data-section={sectionKey}>
      <div className="flex items-baseline justify-between mb-1">
        <h3 className="text-xs text-text-dim">{label}</h3>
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

/**
 * A compact row has no section heading, so it names the meal type itself, like
 * the skipped row: "Dinner — paneer tikka". A meal Jarvis logged often has no
 * name, only the description the owner gave.
 */
function compactLabel(meal: NutritionLogWithIngredients): string {
  const name = meal.meal_name || meal.description;
  const type = capitalize(meal.meal_type);
  return name ? `${type} — ${name}` : type;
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
        <span className="text-text-muted">{meal.total_kcal ?? "—"} kcal</span>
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
            <MealIngredientEditForm meal={meal} onClose={onCloseEdit} />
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
  mealType: MandatoryMealType;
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

function MealIngredientEditForm({
  meal,
  onClose,
}: {
  meal: NutritionLogWithIngredients;
  onClose: () => void;
}) {
  const {
    ingredients,
    setIngredients,
    time,
    setTime,
    cheat,
    setCheat,
    preparedG,
    setPreparedG,
    consumedG,
    setConsumedG,
    splitOpen,
    setSplitOpen,
    setPortionTouched,
    recipeKcal,
    scaledTotalKcal,
    portionActive,
    submit,
    isSaving,
  } = useMealEditor(meal, onClose);

  return (
    <div className="mt-2 pt-2 border-t border-border-subtle space-y-3 text-xs">
      <div className="flex items-baseline justify-between">
        <span className="text-text-secondary text-sm">
          Total
          {portionActive && (
            <span className="text-text-muted text-xs ml-1">
              ({Math.round(consumedG)}g of {Math.round(preparedG)}g)
            </span>
          )}
        </span>
        <span className="font-mono text-sm text-text-primary">
          {Math.round(portionActive ? scaledTotalKcal : recipeKcal)} kcal
        </span>
      </div>

      {splitOpen ? (
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-1">
            <span className="text-text-dim text-xs">Prepared (g)</span>
            <input
              type="number"
              min="0"
              step="1"
              value={preparedG}
              onChange={(e) => {
                setPreparedG(Number(e.target.value));
                setPortionTouched(true);
              }}
              className="font-mono text-sm px-2 py-1 border border-border-subtle rounded w-20"
              aria-label="Prepared (g)"
            />
          </label>
          <label className="flex items-center gap-1">
            <span className="text-text-dim text-xs">You ate (g)</span>
            <input
              type="number"
              min="0"
              step="1"
              value={consumedG}
              onChange={(e) => {
                setConsumedG(Number(e.target.value));
                setPortionTouched(true);
              }}
              className="font-mono text-sm px-2 py-1 border border-border-subtle rounded w-20"
              aria-label="You ate (g)"
            />
          </label>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => {
            setSplitOpen(true);
            setPortionTouched(true);
          }}
          className="text-text-muted text-xs hover:text-text-primary"
        >
          ✐ split portion (you ate part of this)
        </button>
      )}

      <IngredientEditor ingredients={ingredients} onChange={setIngredients} />

      <div className="flex items-center gap-3 pt-2 border-t border-border-subtle">
        <label className="flex items-center gap-1">
          <span className="text-text-dim">Time</span>
          <input
            type="time"
            value={time}
            onChange={(e) => setTime(e.target.value)}
            className="px-2 py-1 border border-border-subtle rounded text-sm"
            aria-label="Consumed at time"
          />
        </label>
        <label className="flex items-center gap-2">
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
          disabled={isSaving}
          className="text-text-primary hover:text-accent-umber disabled:opacity-50"
        >
          {isSaving ? "Saving…" : "Save"}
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
