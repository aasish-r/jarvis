import { useState } from "react";
import { Button } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface GuidelineListViewItem {
  id: string;
  text: string;
  is_hard?: boolean;
  dow_mask?: string;
  status?: string;
}

export interface GuidelineListViewPayload extends Record<string, unknown> {
  guidelines: GuidelineListViewItem[];
}

interface GuidelineListViewProps
  extends ViewComponentProps<GuidelineListViewPayload> {
  /**
   * Workspace-only affordance for the heavy edit form. The Pane host does not
   * provide it, so inline actions stay single-step there.
   */
  onEdit?: (guideline: GuidelineListViewItem) => void;
  /** Called after an inline action resolves so a Workspace can refetch. */
  onActionComplete?: () => void;
}

function dowLabel(mask: string): string {
  if (mask === "MTWTFSS") return "every day";
  if (mask === "MTWTF--") return "weekdays";
  if (mask === "-----SS") return "weekends";

  const days = ["M", "T", "W", "T", "F", "S", "S"];
  const active: string[] = [];
  for (let i = 0; i < mask.length && i < days.length; i++) {
    if (mask[i] !== "-") active.push(days[i]);
  }
  return active.join(", ") || "no days";
}

export function GuidelineListView({
  payload,
  componentId,
  actions,
  onEdit,
  onActionComplete,
}: GuidelineListViewProps) {
  const viewActions = useViewActions();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [hardById, setHardById] = useState<Record<string, boolean>>({});
  const [pendingById, setPendingById] = useState<Record<string, boolean>>({});
  const guidelines = payload.guidelines ?? [];
  const canInvoke = Boolean(componentId && viewActions);
  const toggleAction = canInvoke ? actions?.toggle : undefined;
  const archiveAction = canInvoke ? actions?.archive : undefined;

  async function invoke(
    actionId: string,
    guidelineId: string,
    params: Record<string, unknown>,
  ) {
    if (!viewActions || !componentId) return;
    setBusyKey(`${actionId}:${guidelineId}`);
    try {
      const result = await viewActions.invokeAction(
        componentId,
        actionId,
        params,
      );
      if (result.status === "pending") {
        setPendingById((prev) => ({ ...prev, [guidelineId]: true }));
      } else if (actionId === "toggle") {
        setHardById((prev) => ({
          ...prev,
          [guidelineId]: Boolean(params.is_hard),
        }));
      }
      onActionComplete?.();
    } finally {
      setBusyKey(null);
    }
  }

  if (guidelines.length === 0) {
    return <p className="text-sm italic text-text-dim">No guidelines to show.</p>;
  }
  return (
    <ul className="space-y-2" data-testid="guidelines-list-view">
      {guidelines.map((guideline) => {
        const isHard = hardById[guideline.id] ?? guideline.is_hard;
        return (
          <li
            key={guideline.id}
            className={`rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm ${
              isHard ? "border-l-[3px] border-l-accent-red" : ""
            }`}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-sm text-text-primary">{guideline.text}</p>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-label text-text-dim">
                  {guideline.dow_mask && (
                    <span>Applies {dowLabel(guideline.dow_mask)}</span>
                  )}
                  {guideline.status && (
                    <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                      {guideline.status}
                    </span>
                  )}
                  {isHard && (
                    <span className="rounded-pill bg-bg-chip px-2 py-0.5 text-accent-red">
                      hard
                    </span>
                  )}
                </div>
              </div>
              {(onEdit || toggleAction || archiveAction) && (
                <div className="flex shrink-0 items-center gap-1">
                  {onEdit && (
                    <Button
                      variant="ghost"
                      size="sm"
                      data-testid={`guideline-action-edit-${guideline.id}`}
                      onClick={() => onEdit(guideline)}
                    >
                      Edit
                    </Button>
                  )}
                  {toggleAction && (
                    <Button
                      variant="ghost"
                      size="sm"
                      data-testid={`guideline-action-toggle-${guideline.id}`}
                      loading={busyKey === `toggle:${guideline.id}`}
                      onClick={() =>
                        void invoke("toggle", guideline.id, {
                          guideline_id: guideline.id,
                          is_hard: !isHard,
                        })
                      }
                    >
                      {isHard ? "Soften" : "Make hard"}
                    </Button>
                  )}
                  {archiveAction && !pendingById[guideline.id] && (
                    <Button
                      variant="ghost"
                      size="sm"
                      data-testid={`guideline-action-archive-${guideline.id}`}
                      loading={busyKey === `archive:${guideline.id}`}
                      onClick={() =>
                        void invoke("archive", guideline.id, {
                          guideline_id: guideline.id,
                        })
                      }
                    >
                      {archiveAction.label}
                    </Button>
                  )}
                </div>
              )}
            </div>
            {pendingById[guideline.id] && (
              <p className="mt-1 text-label text-text-dim">
                Confirm in the panel.
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}
