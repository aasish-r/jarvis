import { useEffect, useRef } from "react";
import type { ProposedDayPlan } from "../types/planner";
import { useAuth } from "../hooks/useAuth";
import { useAiPlan } from "../hooks/useAiPlan";
import { proposalStore } from "../stores/proposalStore";
import type { ViewComponentProps } from "./registry";

export interface DayPlanViewWarning {
  guideline_id?: string;
  detail: string;
}

export interface DayPlanViewPayload extends Record<string, unknown> {
  date: string;
  proposal: ProposedDayPlan;
  task_titles?: Record<string, string>;
  soft_warnings?: DayPlanViewWarning[];
  /**
   * Original indices of the blocks to show. Omitted renders every block; a
   * Workspace that composes this Pane (the Planner) narrows it to the blocks
   * matching the active life-area filter without renumbering accept/reject.
   */
  visible_block_indices?: number[];
}

function humanize(value: string): string {
  return value.replace(/_/g, " ");
}

function BlockLabel({
  block,
  taskTitles,
}: {
  block: ProposedDayPlan["blocks"][number];
  taskTitles: Record<string, string>;
}) {
  const titles = (block.task_ids ?? [])
    .map((id) => taskTitles[id])
    .filter((title): title is string => Boolean(title));
  if (titles.length > 0) return <>{titles.join(", ")}</>;
  return <>{humanize(block.block_type)}</>;
}

/**
 * The proposed day plan, rendered from the Conversation. Blocks accept or
 * reject individually; accepting commits the block through the existing slot
 * creation path via the shared `useAiPlan` machinery, while rejecting only
 * records the decision.
 */
export function DayPlanView({ payload }: ViewComponentProps<DayPlanViewPayload>) {
  const { user } = useAuth();
  const userId = user?.id ?? "";
  const date = payload.date;
  const {
    proposal,
    blockStatuses,
    acceptBlock,
    rejectBlock,
    approveAll,
    rejectAll,
  } = useAiPlan(date, userId);

  // Seed the shared proposal store once per distinct plan so the Planner page
  // and this view act on the same proposal without a refetch resetting the
  // accept/reject decisions.
  const syncedKey = useRef<string | null>(null);
  const proposalKey = JSON.stringify(payload.proposal);
  useEffect(() => {
    if (!payload.proposal || syncedKey.current === proposalKey) return;
    syncedKey.current = proposalKey;
    proposalStore.setKey(userId, date);
    proposalStore.setProposal(payload.proposal);
  }, [proposalKey, userId, date, payload.proposal]);

  const active = proposal ?? payload.proposal;
  const blocks = active?.blocks ?? [];
  const taskTitles = payload.task_titles ?? {};
  const statusOf = (index: number) => blockStatuses[index] ?? "pending";
  const visibleIndices = payload.visible_block_indices
    ? new Set(payload.visible_block_indices)
    : null;
  const renderIndices = blocks
    .map((_, index) => index)
    .filter((index) => !visibleIndices || visibleIndices.has(index));
  const pendingCount = renderIndices.filter(
    (index) => statusOf(index) === "pending",
  ).length;

  if (blocks.length === 0) {
    return (
      <p className="text-sm italic text-text-dim">
        I couldn&apos;t find anything to schedule today.
      </p>
    );
  }

  return (
    <div className="space-y-3" data-testid="day-plan-view">
      {active?.plan_summary && (
        <p className="text-sm text-text-secondary">{active.plan_summary}</p>
      )}

      <ul className="space-y-2">
        {renderIndices.map((index) => {
          const block = blocks[index];
          const status = statusOf(index);
          return (
            <li
              key={`${block.starts_at}-${index}`}
              data-testid="plan-block"
              className="rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm"
            >
              <div className="flex items-baseline justify-between gap-2">
                <p className="text-sm text-text-primary">
                  <BlockLabel block={block} taskTitles={taskTitles} />
                </p>
                <span className="shrink-0 text-label text-text-dim">
                  {block.starts_at}–{block.ends_at}
                </span>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-label text-text-dim">
                <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                  {humanize(block.block_type)}
                </span>
                {block.life_area && (
                  <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                    {block.life_area}
                  </span>
                )}
              </div>
              {block.reasoning && (
                <p className="mt-1 text-xs text-text-dim">{block.reasoning}</p>
              )}

              <div className="mt-2 flex items-center gap-2">
                {status === "pending" ? (
                  <>
                    <button
                      type="button"
                      data-testid="plan-accept"
                      onClick={() => void acceptBlock(index)}
                      className="rounded bg-accent-gold px-3 py-1 text-xs text-black transition-opacity hover:opacity-90"
                    >
                      Accept
                    </button>
                    <button
                      type="button"
                      data-testid="plan-reject"
                      onClick={() => void rejectBlock(index)}
                      className="rounded-md border border-border-default px-3 py-1 text-xs text-text-secondary transition-colors hover:text-text-primary"
                    >
                      Reject
                    </button>
                  </>
                ) : (
                  <span className="text-label text-text-dim">
                    {status === "accepted" ? "Accepted" : "Rejected"}
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ul>

      {(payload.soft_warnings ?? []).length > 0 && (
        <ul className="space-y-1">
          {(payload.soft_warnings ?? []).map((warning, index) => (
            <li key={index} className="text-xs text-accent-gold">
              {warning.detail}
            </li>
          ))}
        </ul>
      )}

      {pendingCount > 1 && (
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void approveAll()}
            className="rounded-md border border-border-default px-3 py-1 text-xs text-text-secondary transition-colors hover:text-text-primary"
          >
            Accept all
          </button>
          <button
            type="button"
            onClick={() => void rejectAll()}
            className="rounded-md border border-border-default px-3 py-1 text-xs text-text-secondary transition-colors hover:text-text-primary"
          >
            Reject all
          </button>
        </div>
      )}
    </div>
  );
}
