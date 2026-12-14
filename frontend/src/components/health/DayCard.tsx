import { useQuery } from "@tanstack/react-query";
import { getDashboard, getMeals } from "../../api/fitness";
import { queryKeys } from "../../lib/queryKeys";
import type { HealthDay } from "../../types/healthPage";
import { Card, Heading, Text } from "../../ui";
import { DayMealsList } from "../DayMealsList";
import { DayWorkoutsList } from "../DayWorkoutsList";

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "Wed 9 Dec". */
function dayTitle(iso: string): string {
  const d = new Date(iso + "T12:00:00");
  return `${WEEKDAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

const KIND_ABSENT: Record<string, string> = {
  weight: "No weigh-in",
  food: "No meals",
  sleep: "No sleep",
  activity: "No steps or workouts",
};

function sleepText(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return m ? `Slept ${h}h ${m}m` : `Slept ${h}h`;
}

/**
 * Everything logged on the picked day, inline and with nothing to expand
 * (#581). Meals and workouts keep their own per-day reads (and so their delete
 * and Undo); the day read carries the rest. A shared viewer has no everyday
 * kinds, so the meal and workout reads (which are the viewer's own) stay off.
 */
export function DayCard({ day }: { day: HealthDay }) {
  const own = day.kinds.length > 0;
  const meals = useQuery({
    queryKey: queryKeys.fitness.meals(day.date),
    queryFn: () => getMeals(day.date),
    staleTime: 30_000,
    enabled: own,
  });
  const dashboard = useQuery({
    queryKey: queryKeys.fitness.dashboard(day.date),
    queryFn: () => getDashboard(day.date),
    staleTime: 30_000,
    enabled: own,
  });

  const mealList = own ? (meals.data?.meals ?? []) : [];
  const workouts = own ? (dashboard.data?.workouts ?? []) : [];
  const settled = !own || (!meals.isLoading && !dashboard.isLoading);
  const hasMeals = mealList.some((m) => !m.is_skipped);

  const present = {
    food: hasMeals || day.kcal !== null,
    sleep: day.sleep_minutes !== null,
    activity: day.steps !== null || workouts.length > 0,
    weight: day.weight_kg !== null,
  };
  const nothing =
    !present.food &&
    !present.sleep &&
    !present.activity &&
    !present.weight &&
    day.episodes.length === 0 &&
    day.cycle_line === null;

  const totals = [
    day.kcal !== null ? `${Math.round(day.kcal)} kcal` : null,
    day.protein_g !== null ? `${Math.round(day.protein_g)} g protein` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <Card aria-label={`Day ${dayTitle(day.date)}`} className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <Heading as="h2" variant="section">
          {dayTitle(day.date)}
        </Heading>
        {totals ? (
          <Text variant="muted" aria-label="Day totals">
            {totals}
          </Text>
        ) : null}
      </div>

      {settled && nothing ? (
        <Text as="p" variant="muted">
          Nothing logged on {dayTitle(day.date)}.
        </Text>
      ) : null}

      {settled && own ? <DayMealsList meals={mealList} compact /> : null}
      {day.sleep_minutes !== null ? (
        <Text as="p" variant="body">
          {sleepText(day.sleep_minutes)}
        </Text>
      ) : null}
      {day.steps !== null ? (
        <Text as="p" variant="body">
          {day.steps.toLocaleString("en-US")} steps
        </Text>
      ) : null}
      {settled && own ? <DayWorkoutsList workouts={workouts} compact /> : null}
      {day.weight_kg !== null ? (
        <Text as="p" variant="body">
          {day.weight_kg} kg
        </Text>
      ) : null}
      {day.episodes.map((episode, index) => (
        <Text as="p" key={`${episode.issue_id}-${index}`} variant="body">
          {episode.title}
          {episode.severity !== null ? ` · severity ${episode.severity}` : ""}
        </Text>
      ))}
      {day.cycle_line ? (
        <Text as="p" variant="body">
          {day.cycle_line}
        </Text>
      ) : null}

      {settled && !nothing
        ? day.kinds
            .filter((kind) => !present[kind])
            .map((kind) => (
              <Text as="p" key={kind} variant="muted">
                {KIND_ABSENT[kind]}
              </Text>
            ))
        : null}
    </Card>
  );
}
