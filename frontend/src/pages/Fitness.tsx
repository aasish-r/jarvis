import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DayWorkoutsList } from "../components/DayWorkoutsList";
import { DietChart } from "../components/DietChart";
import { FitnessCaptureBox } from "../components/FitnessCaptureBox";
import { FitnessHeader } from "../components/FitnessHeader";
import { FitnessStatRow } from "../components/FitnessStatRow";
import { MealDatePicker } from "../components/MealDatePicker";
import { PendingMealCard } from "../components/PendingMealCard";
import { ProfileSetupBanner } from "../components/ProfileSetupBanner";
import { WorkoutHeatmap } from "../components/WorkoutHeatmap";
import { useApproveSuggestion } from "../hooks/useApproveSuggestion";
import { useCapture } from "../hooks/useCapture";
import { useDeficitSeries } from "../hooks/useDeficitSeries";
import { useFitnessDashboard } from "../hooks/useFitnessDashboard";
import { useMealsByDate } from "../hooks/useMealsByDate";
import { useProfile } from "../hooks/useProfile";
import { useUpdateSuggestion } from "../hooks/useUpdateSuggestion";
import { ViewComponentHost, type NutritionLogMeal } from "../viewComponents";
import api from "../api/client";
import { todayLocalIso } from "../lib/dates";
import type { NutritionLogWithIngredients } from "../types/fitness";
import type { Suggestion } from "../types/api";

function todayIso() {
  return todayLocalIso();
}

function isValidIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value);
}

// The Workspace and the Pane render the same `nutrition.log` View Component;
// this only reshapes the richer day response into its payload contract.
function toNutritionLogMeals(
  meals: NutritionLogWithIngredients[],
): NutritionLogMeal[] {
  return meals.map((meal) => ({
    id: meal.id,
    date: meal.date,
    meal_type: meal.meal_type,
    meal_name: meal.meal_name,
    description:
      meal.ingredients
        .map((ingredient) => ingredient.name)
        .filter(Boolean)
        .join(", ") ||
      meal.meal_name ||
      meal.meal_type,
    total_kcal: meal.total_kcal,
    is_skipped: meal.is_skipped,
  }));
}

export function Fitness() {
  const today = todayIso();
  const [params, setParams] = useSearchParams();
  const { profile } = useProfile();

  const rawDateParam = params.get("date");
  // Defensive: clamp invalid or future dates back to today.
  const selectedDate =
    rawDateParam && isValidIsoDate(rawDateParam) && rawDateParam <= today
      ? rawDateParam
      : today;

  function setSelectedDate(next: string) {
    const nextParams = new URLSearchParams(params);
    if (next === today) {
      nextParams.delete("date");
    } else {
      nextParams.set("date", next);
    }
    setParams(nextParams, { replace: false });
  }

  const { data: dashboard } = useFitnessDashboard(selectedDate);
  const { data: deficit } = useDeficitSeries("7d");

  // Meal list query follows the selected physical day. Returns full
  // NutritionLogWithIngredients per /api/fitness/meals.
  const { data: mealDayMeals, isLoading: mealsLoading } =
    useMealsByDate(selectedDate);

  const capture = useCapture();
  const approve = useApproveSuggestion(selectedDate);
  const update = useUpdateSuggestion();
  const [pending, setPending] = useState<Suggestion[]>([]);

  const showProfileBanner = profile && !profile.is_complete;
  // The full NutritionLogWithIngredients[] from /api/fitness/meals is mapped to
  // the nutrition.log View Component's payload. While the fetch is in flight,
  // render an empty list so the picker stays responsive.
  const meals = mealDayMeals?.meals ?? [];

  return (
    <div className="px-6 py-8 max-w-3xl">
      <FitnessHeader />
      {showProfileBanner && <ProfileSetupBanner />}

      <>
          <FitnessCaptureBox
            isLoading={capture.isPending}
            onSubmit={async (text) => {
              const res = await capture.mutateAsync({
                text,
                source_type: "fitness_page",
                date: selectedDate,
              });
              // Only meal suggestions render inline; workout / weight / fitness_milestone
              // are reviewed in the bell, where their type-specific cards already exist.
              const meals = res.suggestions.filter((s) => s.type === "meal");
              setPending((prev) => [...meals, ...prev]);
            }}
          />

          {pending.map((s) => (
            <PendingMealCard
              key={s.id}
              suggestion={s}
              onApprove={(id, kcal) => {
                approve.mutate({ suggestionId: id, optimisticKcalDelta: kcal });
                setPending((prev) => prev.filter((x) => x.id !== id));
              }}
              onDismiss={async (id) => {
                await api.post(`/suggestions/${id}/dismiss`);
                setPending((prev) => prev.filter((x) => x.id !== id));
              }}
              onEdit={(id, parsed_data) =>
                update.mutate({
                  suggestionId: id,
                  parsed_data: parsed_data as unknown as Record<string, unknown>,
                })
              }
            />
          ))}

          {dashboard && <FitnessStatRow dashboard={dashboard} />}
          {dashboard?.activity && <p className="-mt-4 mb-6 text-sm text-text-muted">{dashboard.activity.steps.toLocaleString()} steps · {dashboard.activity.source_label ?? "Health Connect"}</p>}
          {dashboard && (
            <DayWorkoutsList
              workouts={dashboard.workouts}
              heading={
                selectedDate === today
                  ? "Today's workouts"
                  : `Workouts · ${new Date(
                      selectedDate + "T12:00:00",
                    ).toLocaleDateString("en-US", {
                      weekday: "short",
                      month: "short",
                      day: "numeric",
                    })}`
              }
            />
          )}

          <section className="mb-6" data-testid="fitness-weight-trend-section">
            <ViewComponentHost
              componentId="fitness.weight_trend"
              payload={{ window: "30d" }}
            />
          </section>

          <section className="mb-6" data-testid="fitness-deficit-section">
            <ViewComponentHost
              componentId="fitness.deficit"
              payload={{ window: "7d", summary: deficit?.summary }}
            />
          </section>

          <DietChart />
          <WorkoutHeatmap />

          <section className="mb-6" data-testid="fitness-nutrition-log-section">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-xs uppercase tracking-wide text-text-dim">
                Meals
              </h2>
              <MealDatePicker
                selectedDate={selectedDate}
                today={today}
                onSelect={setSelectedDate}
              />
            </div>
            <ViewComponentHost
              componentId="nutrition.log"
              payload={{
                date: selectedDate,
                meals: mealsLoading ? [] : toNutritionLogMeals(meals),
              }}
            />
          </section>
      </>
    </div>
  );
}
