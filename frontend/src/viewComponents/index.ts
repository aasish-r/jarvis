import { ConfirmationCard, type ConfirmationPayload } from "./ConfirmationCard";
import { DeficitView, type DeficitPayload } from "./DeficitView";
import { DayPlanView, type DayPlanViewPayload } from "./DayPlanView";
import { GoalListView, type GoalListViewPayload } from "./GoalListView";
import { GuidelineListView, type GuidelineListViewPayload } from "./GuidelineListView";
import { MoodView, type MoodViewPayload } from "./MoodView";
import { NutritionLogView, type NutritionLogPayload } from "./NutritionLogView";
import {
  SessionResolutionView,
  type SessionResolutionPayload,
} from "./SessionResolutionView";
import { SleepView, type SleepViewPayload } from "./SleepView";
import { TaskBacklogView, type TaskBacklogPayload } from "./TaskBacklogView";
import { TaskBoardView, type TaskBoardPayload } from "./TaskBoardView";
import { TaskListView, type TaskListViewPayload } from "./TaskListView";
import { TaskTodayView, type TaskTodayPayload } from "./TaskTodayView";
import { WeightTrendView, type WeightTrendPayload } from "./WeightTrendView";
import { registerViewComponent } from "./registry";

export * from "./registry";
export * from "./ViewComponentHost";
export * from "./TaskListView";
export * from "./TaskSummaryList";
export * from "./TaskBoardView";
export * from "./TaskBacklogView";
export * from "./TaskTodayView";
export * from "./GoalListView";
export * from "./GuidelineListView";
export * from "./ConfirmationCard";
export * from "./DayPlanView";
export * from "./ViewActionsContext";
export * from "./WorkspaceView";
export * from "./WeightTrendView";
export * from "./DeficitView";
export * from "./NutritionLogView";
export * from "./SessionResolutionView";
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
    form: "both",
    component: TaskListView,
    actions: {
      complete: { capability: "tasks.complete", label: "Complete" },
      skip: { capability: "tasks.skip", label: "Skip" },
      defer: { capability: "tasks.defer", label: "Defer" },
      delete: { capability: "tasks.delete", label: "Delete" },
    },
  });
  registerViewComponent<TaskBoardPayload>({
    id: "tasks.board",
    title: "Task board",
    form: "both",
    component: TaskBoardView,
    actions: {
      complete: { capability: "tasks.complete", label: "Complete" },
      skip: { capability: "tasks.skip", label: "Skip" },
      start: { capability: "tasks.start", label: "Start" },
      defer: { capability: "tasks.defer", label: "Defer" },
      reschedule: { capability: "tasks.reschedule", label: "Reschedule" },
      update: { capability: "tasks.update", label: "Update" },
      reorder: { capability: "tasks.reorder", label: "Reorder" },
    },
  });
  registerViewComponent<TaskBacklogPayload>({
    id: "tasks.backlog",
    title: "Task backlog",
    form: "pane",
    component: TaskBacklogView,
    actions: {
      complete: { capability: "tasks.complete", label: "Complete" },
      skip: { capability: "tasks.skip", label: "Skip" },
      defer: { capability: "tasks.defer", label: "Defer" },
      reschedule: { capability: "tasks.reschedule", label: "Reschedule" },
      reorder: { capability: "tasks.reorder", label: "Reorder" },
    },
  });
  registerViewComponent<TaskTodayPayload>({
    id: "tasks.today",
    title: "Today's tasks",
    form: "both",
    component: TaskTodayView,
    actions: {
      complete: { capability: "tasks.complete", label: "Complete" },
      skip: { capability: "tasks.skip", label: "Skip" },
      defer: { capability: "tasks.defer", label: "Defer" },
      reschedule: { capability: "tasks.reschedule", label: "Reschedule" },
      reorder: { capability: "tasks.reorder", label: "Reorder" },
    },
  });
  registerViewComponent<DayPlanViewPayload>({
    id: "planner.dayPlan",
    title: "Your day plan",
    form: "pane",
    component: DayPlanView,
    actions: {
      accept: { capability: "planner.accept_block", label: "Accept" },
      reject: { capability: "planner.reject_block", label: "Reject" },
      create_slot: { capability: "planner.create_slot", label: "Create slot" },
      update_slot: { capability: "planner.update_slot", label: "Update slot" },
      delete_slot: { capability: "planner.delete_slot", label: "Delete slot" },
    },
  });
  registerViewComponent<GoalListViewPayload>({
    id: "goals.list",
    title: "Goal list",
    form: "both",
    component: GoalListView,
    actions: {
      status: { capability: "goals.update", label: "Toggle status" },
      delete: { capability: "goals.delete", label: "Delete" },
    },
  });
  registerViewComponent<GuidelineListViewPayload>({
    id: "guidelines.list",
    title: "Guideline list",
    form: "both",
    component: GuidelineListView,
    actions: {
      toggle: { capability: "guidelines.update", label: "Toggle strictness" },
      archive: { capability: "guidelines.archive", label: "Archive" },
    },
  });
  registerViewComponent<ConfirmationPayload>({
    id: CONFIRMATION_COMPONENT_ID,
    title: "Confirm action",
    form: "pane",
    component: ConfirmationCard,
  });
  registerViewComponent<WeightTrendPayload>({
    id: "fitness.weight_trend",
    title: "Weight trend",
    form: "both",
    component: WeightTrendView,
    actions: {
      log_weight: { capability: "fitness.log_weight", label: "Log weight" },
    },
  });
  registerViewComponent<DeficitPayload>({
    id: "fitness.deficit",
    title: "Calorie deficit",
    form: "both",
    component: DeficitView,
    actions: {
      log_workout: { capability: "fitness.log_workout", label: "Log workout" },
    },
  });
  registerViewComponent<NutritionLogPayload>({
    id: "nutrition.log",
    title: "Nutrition log",
    form: "both",
    component: NutritionLogView,
    actions: {
      log_meal: { capability: "nutrition.log_meal", label: "Log meal" },
      edit: { capability: "nutrition.update_log", label: "Edit meal" },
      skip: { capability: "nutrition.skip_meal", label: "Skip meal" },
      delete: { capability: "nutrition.delete_log", label: "Delete meal" },
    },
  });
  registerViewComponent<SleepViewPayload>({
    id: "sleep.summary",
    title: "Sleep",
    form: "both",
    component: SleepView,
    actions: {
      log: { capability: "sleep.log", label: "Log sleep" },
    },
  });
  registerViewComponent<MoodViewPayload>({
    id: "mental.mood",
    title: "Mood",
    form: "both",
    component: MoodView,
    actions: {
      log: { capability: "mental.log_session", label: "Log session" },
    },
  });
  registerViewComponent<SessionResolutionPayload>({
    id: "planner.sessionResolution",
    title: "Session check-in",
    form: "pane",
    component: SessionResolutionView,
    actions: {
      resolve: { capability: "planner.resolve_session", label: "Resolve session" },
    },
  });
}

registerDefaultViewComponents();
