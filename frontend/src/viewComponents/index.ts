import { ConfirmationCard, type ConfirmationPayload } from "./ConfirmationCard";
import { MoodView, type MoodViewPayload } from "./MoodView";
import { NutritionLogView, type NutritionLogPayload } from "./NutritionLogView";
import { TaskListView, type TaskListViewPayload } from "./TaskListView";
import { SleepView, type SleepViewPayload } from "./SleepView";
import { WeightTrendView, type WeightTrendPayload } from "./WeightTrendView";
import { registerViewComponent } from "./registry";

export * from "./registry";
export * from "./ViewComponentHost";
export * from "./TaskListView";
export * from "./ConfirmationCard";
export * from "./ViewActionsContext";
export * from "./WeightTrendView";
export * from "./NutritionLogView";
export * from "./SleepView";
export * from "./MoodView";

export const CONFIRMATION_COMPONENT_ID = "assistant.confirmation";

let registered = false;

function registerDefaultViewComponents(): void {
  if (registered) return;
  registered = true;
  registerViewComponent<TaskListViewPayload>({
    id: "tasks.list",
    title: "Task list",
    component: TaskListView,
  });
  registerViewComponent<ConfirmationPayload>({
    id: CONFIRMATION_COMPONENT_ID,
    title: "Confirm action",
    component: ConfirmationCard,
  });
  registerViewComponent<WeightTrendPayload>({
    id: "fitness.weight_trend",
    title: "Weight trend",
    component: WeightTrendView,
  });
  registerViewComponent<NutritionLogPayload>({
    id: "nutrition.log",
    title: "Nutrition log",
    component: NutritionLogView,
  });
  registerViewComponent<SleepViewPayload>({
    id: "sleep.summary",
    title: "Sleep",
    component: SleepView,
  });
  registerViewComponent<MoodViewPayload>({
    id: "mental.mood",
    title: "Mood",
    component: MoodView,
  });
}

registerDefaultViewComponents();
