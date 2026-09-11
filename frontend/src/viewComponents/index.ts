import { ConfirmationCard, type ConfirmationPayload } from "./ConfirmationCard";
import { DayPlanView, type DayPlanViewPayload } from "./DayPlanView";
import { TaskListView, type TaskListViewPayload } from "./TaskListView";
import { registerViewComponent } from "./registry";

export * from "./registry";
export * from "./ViewComponentHost";
export * from "./TaskListView";
export * from "./ConfirmationCard";
export * from "./DayPlanView";
export * from "./ViewActionsContext";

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
  registerViewComponent<DayPlanViewPayload>({
    id: "planner.dayPlan",
    title: "Your day plan",
    component: DayPlanView,
  });
  registerViewComponent<ConfirmationPayload>({
    id: CONFIRMATION_COMPONENT_ID,
    title: "Confirm action",
    component: ConfirmationCard,
  });
}

registerDefaultViewComponents();
