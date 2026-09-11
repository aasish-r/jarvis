import { ConfirmationCard, type ConfirmationPayload } from "./ConfirmationCard";
import { GoalListView, type GoalListViewPayload } from "./GoalListView";
import { GuidelineListView, type GuidelineListViewPayload } from "./GuidelineListView";
import { TaskListView, type TaskListViewPayload } from "./TaskListView";
import { registerViewComponent } from "./registry";

export * from "./registry";
export * from "./ViewComponentHost";
export * from "./TaskListView";
export * from "./GoalListView";
export * from "./GuidelineListView";
export * from "./ConfirmationCard";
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
  registerViewComponent<GoalListViewPayload>({
    id: "goals.list",
    title: "Goal list",
    component: GoalListView,
  });
  registerViewComponent<GuidelineListViewPayload>({
    id: "guidelines.list",
    title: "Guideline list",
    component: GuidelineListView,
  });
  registerViewComponent<ConfirmationPayload>({
    id: CONFIRMATION_COMPONENT_ID,
    title: "Confirm action",
    component: ConfirmationCard,
  });
}

registerDefaultViewComponents();
