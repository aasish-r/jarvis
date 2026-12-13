import { useMemo, useState } from "react";
import { useInRouterContext, useNavigate } from "react-router-dom";
import { GoalDeleteButton } from "../components/GoalDeleteButton";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { addDays, formatMonthDay, mondayOf, todayLocalIso } from "../lib/dates";
import type {
  CommitmentDayState,
  CommitmentState,
  GoalCommitment,
} from "../types/goals";
import { Button, SectionLabel, cn } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface GoalListViewItem {
  id: string;
  name: string;
  description?: string;
  why?: string;
  category?: string;
  life_area?: string;
  parent_goal_id?: string | null;
  status?: string;
  current_value?: number;
  target_value?: number | null;
  target_unit?: string | null;
  deadline?: string | null;
  /** Additive week read; absent on older payloads (#263). */
  commitments?: GoalCommitment[];
}

export interface GoalListViewPayload extends Record<string, unknown> {
  goals: GoalListViewItem[];
}

interface GoalListViewProps extends ViewComponentProps<GoalListViewPayload> {
  /**
   * Workspace-only affordance for the heavy edit form. The Pane host does not
   * provide it, so inline actions stay single-step there.
   */
  onEdit?: (goal: GoalListViewItem) => void;
  /**
   * Workspace-only affordance for adding a commitment (a goal-linked repeating
   * task). The Pane host does not provide it, so the Assistant's read-only view
   * keeps the section but loses the create gesture.
   */
  onAddCommitment?: (goal: GoalListViewItem) => void;
  /**
   * Workspace-only affordance for editing a habit. It addresses the series
   * directly, so it works on a day with no occurrence row (a quota always, and
   * a date-set habit outside its days). The Pane host omits it.
   */
  onEditCommitment?: (
    goal: GoalListViewItem,
    commitment: GoalCommitment,
  ) => void;
  /**
   * Workspace-only affordance for stopping a habit. Stopping keeps the days
   * already logged and ends future expectations; it is the same series write
   * the edit sheet's stop uses. The Pane host omits it.
   */
  onStopCommitment?: (
    goal: GoalListViewItem,
    commitment: GoalCommitment,
  ) => void;
  /** Called after an inline action resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
  /**
   * Workspace-only hierarchy. When true, child goals nest beneath their parent
   * (visibly indented by `parent_goal_id`). The Pane host omits this, so the
   * Pane keeps the flat list.
   */
  nested?: boolean;
}

function buildGoalTree(goals: GoalListViewItem[]) {
  const byId = new Set(goals.map((goal) => goal.id));
  const childrenByParentId = new Map<string, GoalListViewItem[]>();

  for (const goal of goals) {
    const parentId = goal.parent_goal_id;
    if (!parentId || !byId.has(parentId)) continue;
    const children = childrenByParentId.get(parentId) ?? [];
    children.push(goal);
    childrenByParentId.set(parentId, children);
  }

  const roots = goals.filter(
    (goal) => !goal.parent_goal_id || !byId.has(goal.parent_goal_id),
  );

  return { roots, childrenByParentId };
}

function progressLabel(goal: GoalListViewItem): string | null {
  const { current_value, target_value, target_unit } = goal;
  if (typeof target_value !== "number") return null;
  const unit = target_unit ? ` ${target_unit}` : "";
  return `${current_value ?? 0} / ${target_value}${unit}`;
}

function toggledStatus(status: string | undefined): "active" | "inactive" {
  return status === "active" ? "inactive" : "active";
}

const WEEKDAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"] as const;

/** The state word a trail mark carries in its `title`/`aria-label`. */
const COMMITMENT_STATE_WORD: Record<CommitmentDayState, string> = {
  done: "done",
  planned: "planned",
  not_planned: "not a planned day",
  missed: "closed quietly",
  skipped: "skipped",
  open: "still open",
};

/**
 * A quota names no day, so its marks never borrow fixed-day words: an unlogged
 * day is simply "not logged", not a day the rule failed to plan.
 */
const QUOTA_STATE_WORD: Record<CommitmentDayState, string> = {
  done: "done",
  planned: "not logged",
  not_planned: "not logged",
  missed: "not logged",
  skipped: "not logged",
  open: "not logged",
};

/**
 * The trail's shape vocabulary. State is carried by fill, border and dash as
 * well as colour, so the trail still reads without it.
 */
const COMMITMENT_MARK_CLASS: Record<CommitmentDayState, string> = {
  done: "border border-accent-umber bg-accent-umber",
  planned: "border border-accent-gold-soft bg-transparent",
  not_planned: "border border-border-default bg-transparent",
  missed: "border border-dashed border-border-default bg-transparent",
  skipped: "border border-border-default bg-transparent",
  open: "border border-accent-umber bg-transparent",
};

/**
 * Today earns a ring only when the day actually expected something. Ringing an
 * off-plan or closed day would invent an obligation.
 */
const TODAY_RING_STATES: readonly CommitmentDayState[] = [
  "done",
  "planned",
  "open",
];

function formatMarkLabel(iso: string, isToday: boolean, word: string): string {
  const parsed = new Date(`${iso}T12:00:00`);
  const date = Number.isNaN(parsed.getTime())
    ? iso
    : parsed.toLocaleDateString("en-US", {
        weekday: "short",
        month: "short",
        day: "numeric",
      });
  return `${date} · ${word}${isToday ? " · today" : ""}`;
}

function weekdayLetter(iso: string): string {
  const parsed = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(parsed.getTime())) return "";
  return WEEKDAY_LETTERS[(parsed.getDay() + 6) % 7];
}

/** The current local week's seven marks, Monday first. */
function CommitmentTrail({ commitment }: { commitment: GoalCommitment }) {
  const today = todayLocalIso();
  const monday = mondayOf(today);
  const isQuota = commitment.cadence_kind === "quota";
  const stateByDate = new Map<string, CommitmentDayState>(
    (commitment.states ?? []).map((entry: CommitmentState) => [
      entry.date,
      entry.state,
    ]),
  );

  return (
    <div
      className="flex shrink-0 items-start gap-1"
      data-testid={`commitment-trail-${commitment.series_id}`}
    >
      {Array.from({ length: 7 }, (_, offset) => {
        const iso = addDays(monday, offset);
        const recorded = stateByDate.get(iso) ?? "not_planned";
        // A quota names no day: only a real completion is marked, so an
        // unlogged day can never render as the hollow "planned, not done" ring.
        const state: CommitmentDayState = isQuota
          ? recorded === "done"
            ? "done"
            : "not_planned"
          : recorded;
        const ringToday = iso === today && TODAY_RING_STATES.includes(state);
        const word = isQuota
          ? QUOTA_STATE_WORD[state]
          : COMMITMENT_STATE_WORD[state];
        const label = formatMarkLabel(iso, ringToday, word);
        return (
          <span key={iso} className="flex w-3 flex-col items-center gap-0.5">
            <span
              role="img"
              aria-label={label}
              title={label}
              data-date={iso}
              data-state={state}
              data-today={ringToday ? "true" : undefined}
              className={cn(
                "flex h-3 w-3 items-center justify-center rounded-sm",
                COMMITMENT_MARK_CLASS[state],
                ringToday && "ring-1 ring-accent-umber",
              )}
            >
              {state === "skipped" && (
                <span aria-hidden="true" className="h-px w-1.5 bg-text-dim" />
              )}
            </span>
            <span
              aria-hidden="true"
              className="text-xs leading-none text-text-dim"
            >
              {weekdayLetter(iso)}
            </span>
          </span>
        );
      })}
    </div>
  );
}

/**
 * The one progress line a row carries. A quota plans its target, not days:
 * `2 of 3 this week · 1 left`, `3 of 3 this week` when met, and
 * `4 done this week` when the target is exceeded — the ratio is never inverted.
 */
function commitmentCount(commitment: GoalCommitment): {
  text: string;
  left: number;
} | null {
  const planned = commitment.planned_this_week;
  const done = commitment.done_this_week;
  const unit = commitment.period === "month" ? "month" : "week";
  if (commitment.cadence_kind === "quota") {
    return {
      text:
        planned > 0 && done <= planned
          ? `${done} of ${planned} this ${unit}`
          : `${done} done this ${unit}`,
      left: commitment.left_this_week,
    };
  }
  if (planned <= 0) return null;
  return {
    text: `${done} of ${planned} this week`,
    left: commitment.left_this_week,
  };
}

/**
 * One habit row: title, this week's count, cadence line, the 7-day trail and the
 * optional Edit habit / Stop habit actions. Exported (#554) so the Goals page's
 * selected-goal Habits section renders the exact same row as the Pane card.
 */
export function CommitmentRow({
  commitment,
  onEdit,
  onStop,
}: {
  commitment: GoalCommitment;
  onEdit?: () => void;
  onStop?: () => void;
}) {
  const count = commitmentCount(commitment);
  // A stopped series keeps its history but has no running expectation to name.
  const cadence = commitment.stopped_at
    ? `${commitment.cadence} · stopped ${formatMonthDay(commitment.stopped_at)}`
    : `${commitment.cadence} · since ${formatMonthDay(commitment.since)}`;

  return (
    <li
      className="border-t border-border-subtle py-1.5 first:border-t-0"
      data-testid={`commitment-row-${commitment.series_id}`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <p className="min-w-0 truncate text-body-sm text-text-primary">
          {commitment.title}
        </p>
        {count && (
          <p className="shrink-0 text-xs tabular-nums text-text-muted">
            {count.text}
            {count.left > 0 && ` · ${count.left} left`}
          </p>
        )}
      </div>
      <div className="mt-0.5 flex items-center justify-between gap-2">
        <p className="min-w-0 truncate text-body-sm text-text-dim">{cadence}</p>
        <CommitmentTrail commitment={commitment} />
      </div>
      {(onEdit || onStop) && !commitment.stopped_at && (
        <div className="mt-1 flex items-center gap-1">
          {onEdit && (
            <Button
              variant="text"
              size="sm"
              data-testid={`habit-edit-${commitment.series_id}`}
              onClick={onEdit}
            >
              Edit habit
            </Button>
          )}
          {onStop && (
            <Button
              variant="text"
              size="sm"
              data-testid={`habit-stop-${commitment.series_id}`}
              onClick={onStop}
            >
              Stop habit
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

/**
 * One goal card's Habits section. It renders only when the payload carries the
 * additive field, so an older payload keeps the shipped card unchanged. Every
 * habit is listed: there is no row cap, so a goal's full set is what the card
 * shows. There is no tick here: this is a read of state, and logging lives on
 * the board.
 */
function GoalCommitments({
  goal,
  status,
  childCommitmentCount,
  onAddCommitment,
  onEditCommitment,
  onStopCommitment,
}: {
  goal: GoalListViewItem;
  status: string | undefined;
  childCommitmentCount: number;
  onAddCommitment?: (goal: GoalListViewItem) => void;
  onEditCommitment?: (
    goal: GoalListViewItem,
    commitment: GoalCommitment,
  ) => void;
  onStopCommitment?: (
    goal: GoalListViewItem,
    commitment: GoalCommitment,
  ) => void;
}) {
  const commitments = goal.commitments;
  if (!commitments) return null;

  return (
    <div
      className="mt-2 border-t border-border-subtle pt-1.5"
      data-testid={`goal-commitments-${goal.id}`}
    >
      <div className="flex items-center justify-between gap-2">
        <SectionLabel>Habits</SectionLabel>
        {onAddCommitment && (
          <Button
            variant="text"
            size="sm"
            data-testid={`goal-add-commitment-${goal.id}`}
            onClick={() => onAddCommitment(goal)}
          >
            + Add habit
          </Button>
        )}
      </div>

      {commitments.length === 0 ? (
        <p className="mt-0.5 text-body-sm italic text-text-dim">
          {childCommitmentCount > 0
            ? `No habits of its own — ${childCommitmentCount} in sub-goals.`
            : "No habits yet — add a repeating practice and it will count toward this goal."}
        </p>
      ) : (
        <>
          <ul className="mt-0.5">
            {commitments.map((commitment) => (
              <CommitmentRow
                key={commitment.series_id}
                commitment={commitment}
                onEdit={
                  onEditCommitment
                    ? () => onEditCommitment(goal, commitment)
                    : undefined
                }
                onStop={
                  onStopCommitment
                    ? () => onStopCommitment(goal, commitment)
                    : undefined
                }
              />
            ))}
          </ul>
          {status === "completed" && (
            <p className="mt-1 text-body-sm text-text-dim">
              Kept running after the goal closed — stop them any time.
            </p>
          )}
        </>
      )}
    </div>
  );
}

const GOAL_NAME_CLASS =
  "block max-w-full text-left text-sm text-text-primary hover:underline";

function goalHref(goal: GoalListViewItem): string {
  return `/goals?goal=${encodeURIComponent(goal.id)}`;
}

/** In-app navigation: the Goals page opens the goal and the Conversation stays open. */
function RoutedGoalName({ goal }: { goal: GoalListViewItem }) {
  const navigate = useNavigate();
  return (
    <button
      type="button"
      className={GOAL_NAME_CLASS}
      onClick={() => navigate(goalHref(goal))}
    >
      {goal.name}
    </button>
  );
}

/**
 * A goal's name opens that goal on the Goals page. A host outside a router
 * (isolated renders) falls back to a plain location change.
 */
function GoalNameLink({ goal }: { goal: GoalListViewItem }) {
  const inRouter = useInRouterContext();
  if (inRouter) return <RoutedGoalName goal={goal} />;
  return (
    <button
      type="button"
      className={GOAL_NAME_CLASS}
      onClick={() => window.location.assign(goalHref(goal))}
    >
      {goal.name}
    </button>
  );
}

export function GoalListView({
  payload,
  componentId,
  actions,
  onEdit,
  onAddCommitment,
  onEditCommitment,
  onStopCommitment,
  onActionComplete,
  nested = false,
}: GoalListViewProps) {
  const viewActions = useViewActions();
  const { run, busyKey, pendingById } = useViewActionInvoker(
    componentId,
    actions,
  );
  const [statusById, setStatusById] = useState<Record<string, string>>({});
  const [removedIds, setRemovedIds] = useState<Set<string>>(new Set());
  const goals = useMemo(
    () => (payload.goals ?? []).filter((goal) => !removedIds.has(goal.id)),
    [payload.goals, removedIds],
  );
  const canInvoke = Boolean(componentId && viewActions);
  const statusAction = canInvoke ? actions?.status : undefined;
  const deleteAction = canInvoke ? actions?.delete : undefined;
  const { roots, childrenByParentId } = useMemo(
    () => buildGoalTree(goals),
    [goals],
  );
  // A parent goal shows its own commitments only, but the quiet line names how
  // many live in the sub-goals below it (from the same payload, no extra read).
  const childCommitmentCountById = useMemo(() => {
    const childrenByParent = new Map<string, GoalListViewItem[]>();
    for (const goal of goals) {
      const parentId = goal.parent_goal_id;
      if (!parentId) continue;
      const children = childrenByParent.get(parentId) ?? [];
      children.push(goal);
      childrenByParent.set(parentId, children);
    }
    const counts = new Map<string, number>();
    function countFor(goalId: string, seen: Set<string>): number {
      const cached = counts.get(goalId);
      if (cached !== undefined) return cached;
      if (seen.has(goalId)) return 0;
      seen.add(goalId);
      let total = 0;
      for (const child of childrenByParent.get(goalId) ?? []) {
        total += child.commitments?.length ?? 0;
        total += countFor(child.id, seen);
      }
      counts.set(goalId, total);
      return total;
    }
    for (const goal of goals) countFor(goal.id, new Set());
    return counts;
  }, [goals]);

  function setGoalStatus(goal: GoalListViewItem, nextStatus: string) {
    // One write through the shared lifecycle: the invoker owns the allowlist
    // guard and the failure toast, so a rejected write is no longer silent.
    void run({
      actionId: "status",
      itemId: goal.id,
      params: { goal_id: goal.id, status: nextStatus },
      failureMessage: "Couldn't update that goal. Try again.",
      onSuccess: (result) => {
        if (result.status !== "pending") {
          setStatusById((prev) => ({ ...prev, [goal.id]: nextStatus }));
        }
        onActionComplete?.();
      },
    });
  }

  if (goals.length === 0) {
    return <p className="text-sm italic text-text-dim">No goals to show.</p>;
  }

  function renderGoal(goal: GoalListViewItem) {
    const progress = progressLabel(goal);
    const status = statusById[goal.id] ?? goal.status;
    const nextStatus = toggledStatus(status);
    const children = nested ? (childrenByParentId.get(goal.id) ?? []) : [];
    return (
      <li
        key={goal.id}
        className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <GoalNameLink goal={goal} />
            {goal.why && (
              <p className="mt-0.5 text-xs italic text-text-muted">
                — {goal.why}
              </p>
            )}
            <div className="mt-1 flex flex-wrap items-center gap-2 text-body-sm text-text-dim">
              {status && (
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {status.replace(/_/g, " ")}
                </span>
              )}
              {goal.life_area && (
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {goal.life_area}
                </span>
              )}
              {progress && <span>{progress}</span>}
              {goal.deadline && (
                <span>Target {formatMonthDay(goal.deadline)}</span>
              )}
            </div>
          </div>
          {(onEdit || statusAction || deleteAction) && (
            <div className="flex shrink-0 items-center gap-1">
              {onEdit && (
                <Button
                  variant="ghost"
                  size="sm"
                  data-testid={`goal-action-edit-${goal.id}`}
                  onClick={() => onEdit(goal)}
                >
                  Edit
                </Button>
              )}
              {statusAction && (
                <Button
                  variant="ghost"
                  size="sm"
                  data-testid={`goal-action-status-${goal.id}`}
                  loading={busyKey === `status:${goal.id}`}
                  onClick={() => setGoalStatus(goal, nextStatus)}
                >
                  {nextStatus === "inactive" ? "Deactivate" : "Activate"}
                </Button>
              )}
              {deleteAction && (
                <GoalDeleteButton
                  goal={goal}
                  testId={`goal-action-delete-${goal.id}`}
                  onChanged={onActionComplete}
                  onRemoved={() =>
                    setRemovedIds((ids) => new Set(ids).add(goal.id))
                  }
                  onRestored={() =>
                    setRemovedIds((ids) => {
                      const next = new Set(ids);
                      next.delete(goal.id);
                      return next;
                    })
                  }
                />
              )}
            </div>
          )}
        </div>
        {pendingById[goal.id] && (
          <p className="mt-1 text-body-sm text-text-dim">
            Confirm in the panel.
          </p>
        )}
        <GoalCommitments
          goal={goal}
          status={status}
          childCommitmentCount={childCommitmentCountById.get(goal.id) ?? 0}
          onAddCommitment={onAddCommitment}
          onEditCommitment={onEditCommitment}
          onStopCommitment={onStopCommitment}
        />
        {children.length > 0 && (
          <ul
            data-testid={`goal-children-${goal.id}`}
            className="mt-2 ml-4 space-y-2 border-l border-border-subtle pl-3"
          >
            {children.map(renderGoal)}
          </ul>
        )}
      </li>
    );
  }

  const rendered = nested ? roots : goals;
  return (
    <ul className="space-y-2" data-testid="goals-list-view">
      {rendered.map(renderGoal)}
    </ul>
  );
}
