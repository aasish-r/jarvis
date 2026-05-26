import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DayMealsList } from "../components/DayMealsList";
import { DayWorkoutsList } from "../components/DayWorkoutsList";
import { FitnessCaptureBox } from "../components/FitnessCaptureBox";
import { FitnessHeader, type FitnessTab } from "../components/FitnessHeader";
import { FitnessStatRow } from "../components/FitnessStatRow";
import { DeficitChart } from "../components/DeficitChart";
import { DietChart } from "../components/DietChart";
import { MealDatePicker } from "../components/MealDatePicker";
import { PendingMealCard } from "../components/PendingMealCard";
import { ProfileSetupBanner } from "../components/ProfileSetupBanner";
import { WeightChart } from "../components/WeightChart";
import { WorkoutHeatmap } from "../components/WorkoutHeatmap";
import { useApproveSuggestion } from "../hooks/useApproveSuggestion";
import { useCapture } from "../hooks/useCapture";
import { useFitnessDashboard } from "../hooks/useFitnessDashboard";
import { useMealsByDate } from "../hooks/useMealsByDate";
import { useProfile } from "../hooks/useProfile";
import { useUpdateSuggestion } from "../hooks/useUpdateSuggestion";
import api from "../api/client";
import { todayLocalIso } from "../lib/dates";
import type { Suggestion } from "../types/api";

function todayIso() {
  return todayLocalIso();
}

function isValidIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value);
}

export function Fitness() {
  const today = todayIso();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as FitnessTab) ?? "physical";

  const rawDateParam = params.get("date");
  // Defensive: clamp invalid or future dates back to today.
  const mealDate =
    rawDateParam && isValidIsoDate(rawDateParam) && rawDateParam <= today
      ? rawDateParam
      : today;

  function setMealDate(next: string) {
    const nextParams = new URLSearchParams(params);
    if (next === today) {
      nextParams.delete("date");
    } else {
      nextParams.set("date", next);
    }
    setParams(nextParams, { replace: false });
  }

  function onTabChange(next: FitnessTab) {
    const nextParams = new URLSearchParams(params);
    nextParams.set("tab", next);
    setParams(nextParams);
  }

  // Primary dashboard query — always today. Drives stat row and is the read-write
  // target for newly approved meals so the optimistic kcal cache lookup keeps working.
  const { data: dashboard } = useFitnessDashboard(today);

  // Meal list query — follows the date picker. Returns full
  // NutritionLogWithIngredients per /api/fitness/meals (Plan 04-03 wire contract).
  // Charts and stat row remain anchored to `dashboard` (today), no regressions there.
  const { data: mealDayMeals, isLoading: mealsLoading } =
    useMealsByDate(mealDate);

  const { profile } = useProfile();
  const capture = useCapture();
  const approve = useApproveSuggestion(today);
  const update = useUpdateSuggestion();
  const [pending, setPending] = useState<Suggestion[]>([]);

  if (tab === "mental") {
    return (
      <div className="px-6 py-8 max-w-3xl">
        <FitnessHeader tab="mental" onTabChange={onTabChange} />
        <p className="font-serif italic text-sm text-text-muted">
          Coming soon — covered in a later spec.
        </p>
      </div>
    );
  }

  const showProfileBanner = profile && !profile.is_complete;
  // Pass the full NutritionLogWithIngredients[] from /api/fitness/meals straight
  // through. No reshaping — DayMealsList expects this shape directly. While the
  // fetch is in flight, render an empty list so the picker stays responsive.
  const meals = mealDayMeals?.meals ?? [];

  return (
    <div className="px-6 py-8 max-w-3xl">
      <FitnessHeader tab="physical" onTabChange={onTabChange} />
      {showProfileBanner && <ProfileSetupBanner />}

      <FitnessCaptureBox
        isLoading={capture.isPending}
        onSubmit={async (text) => {
          const res = await capture.mutateAsync({
            text,
            source_type: "fitness_page",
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
      {dashboard && <DayWorkoutsList workouts={dashboard.workouts} />}
      <WeightChart />
      <DietChart />
      <DeficitChart />
      <WorkoutHeatmap />
      <DayMealsList
        selectedDate={mealDate}
        today={today}
        headerControl={
          <MealDatePicker
            selectedDate={mealDate}
            today={today}
            onSelect={setMealDate}
          />
        }
        meals={mealsLoading ? [] : meals}
      />
    </div>
  );
}
