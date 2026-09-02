import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DayMealsList } from "../components/DayMealsList";
import { DayWorkoutsList } from "../components/DayWorkoutsList";
import { FitnessCaptureBox } from "../components/FitnessCaptureBox";
import { FitnessHeader } from "../components/FitnessHeader";
import { HealthIssuesTab } from "../components/HealthIssuesTab";
import { FitnessStatRow } from "../components/FitnessStatRow";
import { DeficitChart } from "../components/DeficitChart";
import { DietChart } from "../components/DietChart";
import { MealDatePicker } from "../components/MealDatePicker";
import { PendingMealCard } from "../components/PendingMealCard";
import { ProfileSetupBanner } from "../components/ProfileSetupBanner";
import { WeightChart } from "../components/WeightChart";
import { PeriodTab } from "../components/PeriodTab";
import { WorkoutHeatmap } from "../components/WorkoutHeatmap";
import { useApproveSuggestion } from "../hooks/useApproveSuggestion";
import { useCapture } from "../hooks/useCapture";
import { useFitnessDashboard } from "../hooks/useFitnessDashboard";
import { useMealsByDate } from "../hooks/useMealsByDate";
import { useProfile } from "../hooks/useProfile";
import { useHealthProfile } from "../contexts/HealthProfileContext";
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
  const { profile } = useProfile();
  const { profile: healthProfile, role, canViewPeriod } = useHealthProfile();
  const shared = role !== "owner";
  const showPeriod = canViewPeriod && (!shared ? profile?.sex_at_birth === "female" : true);
  const requestedTab = params.get("tab");
  const selectedTab = requestedTab === "period" && showPeriod ? "period" : shared ? "issues" : requestedTab === "issues" ? "issues" : "fitness";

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

  function setSelectedTab(next: "fitness" | "issues" | "period") {
    const nextParams = new URLSearchParams(params);
    if (next === "fitness") {
      nextParams.delete("tab");
    } else {
      nextParams.set("tab", next);
    }
    setParams(nextParams, { replace: false });
  }

  const { data: dashboard } = useFitnessDashboard(selectedDate);

  // Meal list query follows the selected physical day. Returns full
  // NutritionLogWithIngredients per /api/fitness/meals.
  const { data: mealDayMeals, isLoading: mealsLoading } =
    useMealsByDate(selectedDate);

  const capture = useCapture();
  const approve = useApproveSuggestion(selectedDate);
  const update = useUpdateSuggestion();
  const [pending, setPending] = useState<Suggestion[]>([]);

  const showProfileBanner = profile && !profile.is_complete;
  // Pass the full NutritionLogWithIngredients[] from /api/fitness/meals straight
  // through. No reshaping — DayMealsList expects this shape directly. While the
  // fetch is in flight, render an empty list so the picker stays responsive.
  const meals = mealDayMeals?.meals ?? [];

  return (
    <div className="px-6 py-8 max-w-3xl">
      {shared ? <header className="mb-6 border-b border-border-subtle pb-3"><p className="text-xs font-medium uppercase tracking-[0.16em] text-text-muted">{healthProfile?.name}’s health</p><h1 className="mt-2 font-serif text-2xl text-text-primary">Physical</h1></header> : <FitnessHeader tab={selectedTab} onTabChange={setSelectedTab} showPeriod={showPeriod} />}
      {showProfileBanner && selectedTab === "fitness" && <ProfileSetupBanner />}

      {selectedTab === "issues" ? <HealthIssuesTab domain="physical" /> : selectedTab === "period" ? <PeriodTab /> : (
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
          <WeightChart />
          <DietChart />
          <DeficitChart />
          <WorkoutHeatmap />
          <DayMealsList
            selectedDate={selectedDate}
            today={today}
            headerControl={
              <MealDatePicker
                selectedDate={selectedDate}
                today={today}
                onSelect={setSelectedDate}
              />
            }
            meals={mealsLoading ? [] : meals}
          />
        </>
      )}
    </div>
  );
}
