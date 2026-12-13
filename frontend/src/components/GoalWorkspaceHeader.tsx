import { useState } from "react";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { formatMonthDay } from "../lib/dates";
import { Button, Chip, Heading, LifeAreaChip } from "../ui";
import { getViewComponent } from "../viewComponents";
import { useViewActions } from "../viewComponents/ViewActionsContext";
import type { WorkspaceGoal } from "./GoalWorkspaceList";

interface Props {
  goal: WorkspaceGoal;
  /** Set for a sub-goal: renders the "‹ parent" link back. */
  parent?: WorkspaceGoal | null;
  onSelectParent?: (goalId: string) => void;
  onEdit: (goalId: string) => void;
  /** Called after a status or delete write resolves so the page refetches. */
  onActionComplete: () => void;
}

/**
 * The selected goal's header. Edit opens the existing form; Deactivate /
 * Activate and Delete are the same `goals.update` / `goals.delete` Capability
 * actions (and delete confirmation) the goal card in the Pane uses.
 */
export function GoalWorkspaceHeader({
  goal,
  parent,
  onSelectParent,
  onEdit,
  onActionComplete,
}: Props) {
  const viewActions = useViewActions();
  const actions = getViewComponent("goals.list")?.actions;
  const { run, busyKey, pendingById } = useViewActionInvoker(
    "goals.list",
    actions,
  );
  // An optimistic status for this goal until the server's status next changes:
  // the refetch after this write, or a later Assistant write, always wins.
  const [statusOverride, setStatusOverride] = useState<{
    id: string;
    status: string;
  } | null>(null);
  const serverStatus = `${goal.id}:${goal.status}`;
  const [seenServerStatus, setSeenServerStatus] = useState(serverStatus);
  if (seenServerStatus !== serverStatus) {
    setSeenServerStatus(serverStatus);
    setStatusOverride(null);
  }
  const canInvoke = Boolean(viewActions);
  const statusAction = canInvoke ? actions?.status : undefined;
  const deleteAction = canInvoke ? actions?.delete : undefined;
  const status =
    statusOverride?.id === goal.id ? statusOverride.status : goal.status;
  const nextStatus = status === "active" ? "inactive" : "active";
  const target =
    typeof goal.target_value === "number"
      ? `Target ${goal.current_value ?? 0} / ${goal.target_value}${goal.unit ? ` ${goal.unit}` : ""}`
      : null;

  function setStatus() {
    void run({
      actionId: "status",
      itemId: goal.id,
      params: { goal_id: goal.id, status: nextStatus },
      failureMessage: "Couldn't update that goal. Try again.",
      onSuccess: (result) => {
        if (result.status !== "pending") {
          setStatusOverride({ id: goal.id, status: nextStatus });
        }
        onActionComplete();
      },
    });
  }

  function remove() {
    void run({
      actionId: "delete",
      itemId: goal.id,
      params: { goal_id: goal.id },
      failureMessage: "Couldn't delete that goal. Try again.",
      onSuccess: () => onActionComplete(),
    });
  }

  return (
    <header data-testid="goal-workspace-header">
      {parent && (
        <Button
          variant="text"
          size="sm"
          data-testid="goal-parent-link"
          className="mb-1"
          onClick={() => onSelectParent?.(parent.id)}
        >
          ‹ {parent.name}
        </Button>
      )}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Heading variant="section" as="h2" className="font-normal">
            {goal.name}
          </Heading>
          {goal.why && (
            <p className="mt-0.5 text-sm italic text-text-muted">
              — {goal.why}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            data-testid={`goal-action-edit-${goal.id}`}
            onClick={() => onEdit(goal.id)}
          >
            Edit
          </Button>
          {statusAction && (
            <Button
              variant="ghost"
              size="sm"
              data-testid={`goal-action-status-${goal.id}`}
              loading={busyKey === `status:${goal.id}`}
              onClick={setStatus}
            >
              {nextStatus === "inactive" ? "Deactivate" : "Activate"}
            </Button>
          )}
          {deleteAction && !pendingById[goal.id] && (
            <Button
              variant="ghost"
              size="sm"
              data-testid={`goal-action-delete-${goal.id}`}
              loading={busyKey === `delete:${goal.id}`}
              onClick={remove}
            >
              {deleteAction.label}
            </Button>
          )}
        </div>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-body-sm text-text-dim">
        {goal.life_area && <LifeAreaChip lifeArea={goal.life_area} />}
        <Chip size="sm">{status.replace(/_/g, " ")}</Chip>
        {target && <span>{target}</span>}
        {goal.deadline && <span>Deadline {formatMonthDay(goal.deadline)}</span>}
      </div>
      {pendingById[goal.id] && (
        <p className="mt-1 text-body-sm text-text-dim">Confirm in the panel.</p>
      )}
    </header>
  );
}
