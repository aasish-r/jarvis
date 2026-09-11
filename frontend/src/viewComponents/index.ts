import { ConfirmationCard, type ConfirmationPayload } from "./ConfirmationCard";
import { DayPlanView, type DayPlanViewPayload } from "./DayPlanView";
import { TaskBacklogView, type TaskBacklogPayload } from "./TaskBacklogView";
import { TaskBoardView, type TaskBoardPayload } from "./TaskBoardView";
import { TaskListView, type TaskListViewPayload } from "./TaskListView";
import { TaskTodayView, type TaskTodayPayload } from "./TaskTodayView";
import { registerViewComponent } from "./registry";

export * from "./registry";
export * from "./ViewComponentHost";
export * from "./TaskListView";
export * from "./TaskSummaryList";
export * from "./TaskBoardView";
export * from "./TaskBacklogView";
export * from "./TaskTodayView";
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
  registerViewComponent<TaskBoardPayload>({
    id: "tasks.board",
    title: "Task board",
    component: TaskBoardView,
  });
  registerViewComponent<TaskBacklogPayload>({
    id: "tasks.backlog",
    title: "Task backlog",
    component: TaskBacklogView,
  });
  registerViewComponent<TaskTodayPayload>({
    id: "tasks.today",
    title: "Today's tasks",
    component: TaskTodayView,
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
