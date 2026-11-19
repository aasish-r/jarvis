import { ConfirmationCard, type ConfirmationPayload } from "./ConfirmationCard";
import {
  DayCalendarPane,
  type DayCalendarPanePayload,
} from "./DayCalendarPane";
import { DeficitView, type DeficitPayload } from "./DeficitView";
import {
  FinanceOverviewView,
  type FinanceOverviewPayload,
} from "./FinanceOverviewView";
import {
  FinanceReviewView,
  type FinanceReviewPayload,
} from "./FinanceReviewView";
import {
  FinanceRenewalView,
  type FinanceRenewalPayload,
} from "./FinanceRenewalView";
import {
  FinanceTrendsView,
  type FinanceTrendsPayload,
} from "./FinanceTrendsView";
import { GoalListView, type GoalListViewPayload } from "./GoalListView";
import {
  GuidelineListView,
  type GuidelineListViewPayload,
} from "./GuidelineListView";
import { MemoryListView, type MemoryListViewPayload } from "./MemoryListView";
import { NoteListView, type NoteListViewPayload } from "./NoteListView";
import { NutritionLogView, type NutritionLogPayload } from "./NutritionLogView";
import { PlanVsActualView, type PlanVsActualPayload } from "./PlanVsActualView";
import {
  SessionResolutionView,
  type SessionResolutionPayload,
} from "./SessionResolutionView";
import {
  SuggestionReviewView,
  type SuggestionReviewPayload,
} from "./SuggestionReviewView";
import { TaskBacklogView, type TaskBacklogPayload } from "./TaskBacklogView";
import { TaskBoardView, type TaskBoardPayload } from "./TaskBoardView";
import { TaskListView, type TaskListViewPayload } from "./TaskListView";
import { TaskTodayView, type TaskTodayPayload } from "./TaskTodayView";
import { WeightTrendView, type WeightTrendPayload } from "./WeightTrendView";
import { WhiteboardView, type WhiteboardViewPayload } from "./WhiteboardView";
import { registerViewComponent, type ViewComponentAction } from "./registry";

export * from "./registry";
export * from "./ViewComponentHost";
export * from "./TaskListView";
export * from "./TaskSummaryList";
export * from "./TaskBoardView";
export * from "./TaskBacklogView";
export * from "./TaskTodayView";
export * from "./WhiteboardView";
export * from "./WhiteboardCard";
export * from "./GoalListView";
export * from "./GuidelineListView";
export * from "./MemoryListView";
export * from "./NoteListView";
export * from "./ConfirmationCard";
export * from "./DayCalendarPane";
export * from "./ViewActionsContext";
export * from "./WorkspaceView";
export * from "./WeightTrendView";
export * from "./DeficitView";
export * from "./FinanceOverviewView";
export * from "./FinanceTrendsView";
export * from "./FinanceReviewView";
export * from "./FinanceRenewalView";
export * from "./NutritionLogView";
export * from "./PlanVsActualView";
export * from "./SessionResolutionView";
export * from "./SuggestionReviewView";

export const CONFIRMATION_COMPONENT_ID = "assistant.confirmation";

/**
 * The five bulk verbs every task View Component shares. Declared once so the
 * action ids and capability names cannot drift between registrations; they must
 * match the backend allowlist (`views.py`).
 */
const TASK_BULK_ACTIONS = {
  bulk_complete: { capability: "tasks.bulk_complete", label: "Complete" },
  bulk_update: { capability: "tasks.bulk_update", label: "Update" },
  bulk_reschedule: {
    capability: "tasks.bulk_reschedule",
    label: "Reschedule",
  },
  bulk_defer: { capability: "tasks.bulk_defer", label: "Defer" },
  bulk_delete: { capability: "tasks.bulk_delete", label: "Delete" },
} satisfies Record<string, ViewComponentAction>;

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
      ...TASK_BULK_ACTIONS,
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
      ...TASK_BULK_ACTIONS,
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
      ...TASK_BULK_ACTIONS,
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
      ...TASK_BULK_ACTIONS,
    },
  });
  registerViewComponent<WhiteboardViewPayload>({
    id: "tasks.whiteboard",
    title: "Whiteboard",
    form: "pane",
    fill: true,
    component: WhiteboardView,
    // Every board gesture is one ambient write: the invoke returns an action id
    // and appends no assistant message, so the board's toast owns Undo (#220).
    actions: {
      complete: { capability: "tasks.complete", label: "Complete" },
      capture: { capability: "tasks.create", label: "Capture" },
      board_update: { capability: "tasks.board_update", label: "Move card" },
    },
  });
  registerViewComponent<DayCalendarPanePayload>({
    id: "planner.dayCalendar",
    title: "Your day",
    form: "pane",
    component: DayCalendarPane,
    actions: {
      complete: { capability: "planner.complete_slot", label: "Complete" },
      uncomplete: {
        capability: "planner.uncomplete_slot",
        label: "Mark as not done",
      },
      update_slot: { capability: "planner.update_slot", label: "Update slot" },
      delete_slot: { capability: "planner.delete_slot", label: "Delete slot" },
      create_slot: { capability: "planner.create_slot", label: "Create slot" },
      finish_focus: { capability: "planner.finish_focus", label: "End focus" },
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
  // The Assistant's remembered facts. Edit and Forget are ambient writes on
  // the trust spine; the Settings section supplies its own adapter when no
  // conversation is mounted (#290).
  registerViewComponent<MemoryListViewPayload>({
    id: "memory.list",
    title: "What Jarvis knows",
    form: "both",
    component: MemoryListView,
    actions: {
      edit: { capability: "memory.update", label: "Edit" },
      forget: { capability: "memory.forget", label: "Forget" },
    },
  });
  // Draws the shared `components/NotesView.tsx` renderer through a thin payload
  // adapter. The Pane host injects no write affordances and the spec declares no
  // actions, so the Pane stays read-only (#309).
  registerViewComponent<NoteListViewPayload>({
    id: "notes.list",
    title: "Notes",
    form: "both",
    component: NoteListView,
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
  });
  registerViewComponent<DeficitPayload>({
    id: "fitness.deficit",
    title: "Calorie deficit",
    form: "both",
    component: DeficitView,
  });
  registerViewComponent<NutritionLogPayload>({
    id: "nutrition.log",
    title: "Nutrition log",
    form: "both",
    component: NutritionLogView,
    actions: {
      edit: { capability: "nutrition.update_log", label: "Edit meal" },
      skip: { capability: "nutrition.skip_meal", label: "Skip meal" },
      delete: { capability: "nutrition.delete_log", label: "Delete meal" },
    },
  });
  registerViewComponent<SessionResolutionPayload>({
    id: "planner.sessionResolution",
    title: "Session check-in",
    form: "pane",
    component: SessionResolutionView,
    actions: {
      resolve: {
        capability: "planner.resolve_session",
        label: "Resolve session",
      },
    },
  });
  // The bell's review surface: a staged suggestion opened as a Conversation.
  // The Pane edits the live staged row (direct edits through the suggestions
  // REST write, chat edits through the Assistant Capabilities) and keeps
  // Approve/Dismiss on the card; it declares no trust-spine action because the
  // suggestion writes are the suggestions domain's own REST surface.
  registerViewComponent<SuggestionReviewPayload>({
    id: "suggestions.review",
    title: "Review suggestion",
    form: "pane",
    component: SuggestionReviewView,
  });
  // Read-only on purpose: the Pane shows the honest numbers and owns no
  // write of its own.
  registerViewComponent<PlanVsActualPayload>({
    id: "coaching.planVsActual",
    title: "Plan vs actual",
    form: "pane",
    component: PlanVsActualView,
  });
  // Pre-rename id, kept for persisted `messages.view_references`.
  registerViewComponent<PlanVsActualPayload>({
    id: "coaching_plan_vs_actual",
    title: "Plan vs actual",
    form: "pane",
    component: PlanVsActualView,
  });
  // Money's itemised Available number, read-only and action-free: the Pane
  // explains the ledger, writes stay in the Money workspace and the Assistant's
  // own Capabilities. Matches the backend `finance.overview` spec (#327).
  registerViewComponent<FinanceOverviewPayload>({
    id: "finance.overview",
    title: "Available",
    form: "pane",
    component: FinanceOverviewView,
  });
  // The spending-trends Pane rides on the existing finance reads (summary opens
  // it beside Available) and shares the Money page's renderer (#328). Matches
  // the backend `finance.trends` spec.
  registerViewComponent<FinanceTrendsPayload>({
    id: "finance.trends",
    title: "Spending trends",
    form: "pane",
    component: FinanceTrendsView,
  });
  // One Money question (a bell item or a "Needs a look" row) opened as a
  // Conversation. A tap on an answer is the `answer` action (the panel-only
  // `finance.answer_review`): the same ledger write the chat makes in words,
  // and the only path that may remove an account ("Not mine"). Matches the
  // backend spec.
  registerViewComponent<FinanceReviewPayload>({
    id: "finance.review",
    title: "Needs a look",
    form: "pane",
    component: FinanceReviewView,
    actions: {
      answer: { capability: "finance.answer_review", label: "Answer" },
    },
  });
  // One Bill about to renew ("Worth renewing?"), opened from a bell
  // `finance_renewal` item. A tap on an answer is the `answer` action (the
  // panel-only `finance.answer_renewal`). Matches the backend spec.
  registerViewComponent<FinanceRenewalPayload>({
    id: "finance.renewal",
    title: "Worth renewing?",
    form: "pane",
    component: FinanceRenewalView,
    actions: {
      answer: { capability: "finance.answer_renewal", label: "Answer" },
    },
  });
}

registerDefaultViewComponents();
