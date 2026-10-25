import { useState } from "react";
import {
  SessionFeedbackForm,
  type SessionResolutionSubmission,
} from "../components/SessionFeedbackForm";
import { timeRangeOf } from "../lib/plannerSlots";
import { hasOutcome } from "../lib/slotStatus";
import type {
  SessionFeedbackOut,
  SlotStatus,
  SlotTaskRef,
} from "../types/planner";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export interface SessionResolutionBlock {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string | null;
  block_type: string;
  effort_category: string | null;
  life_area?: string;
  status: SlotStatus;
  notes: string | null;
  /** The occurrence's attached tasks; the check-in lists them read-only (#236). */
  tasks?: SlotTaskRef[];
}

export interface SessionResolutionPayload extends Record<string, unknown> {
  block: SessionResolutionBlock;
  feedback?: SessionFeedbackOut | null;
}

function meta(block: SessionResolutionBlock): string {
  const parts = [block.block_type.replace(/_/g, " ")];
  if (block.effort_category) {
    parts.push(block.effort_category.replace(/_/g, " "));
  }
  return parts.join(" · ");
}

function FeedbackSummary({
  feedback,
}: {
  feedback: SessionResolutionPayload["feedback"];
}) {
  return (
    <div className="space-y-2" data-testid="session-resolution-saved">
      <p className="text-sm text-text-primary">Marked done.</p>
      <p className="text-xs text-text-muted">
        Focus {feedback?.focus_rating ?? "–"} / 5 · Work{" "}
        {feedback?.work_rating ?? "–"} / 5
      </p>
      {feedback?.note && (
        <p className="text-xs italic text-text-muted">“{feedback.note}”</p>
      )}
    </div>
  );
}

/**
 * The session-resolution Pane: mark a focus or task session done from the
 * Conversation. The write is a single allowlisted action that runs through the
 * trust spine, so the component stays presentational and this flow has no
 * drill-down route. There is no "missed" outcome — dropping a block is the
 * block's own cancel gesture.
 */
export function SessionResolutionView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<SessionResolutionPayload>) {
  const viewActions = useViewActions();
  const block = payload.block;
  const canInvoke = Boolean(componentId && viewActions && actions?.resolve);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resolved = submitted || (hasOutcome(block) && payload.feedback != null);

  async function handleSubmit(submission: SessionResolutionSubmission) {
    if (!viewActions || !componentId || !actions?.resolve) return;
    setError(null);
    const result = await viewActions.invokeAction(componentId, "resolve", {
      block_id: block.id,
      outcome: "done",
      focus_rating: submission.focus_rating,
      work_rating: submission.work_rating,
      note: submission.note,
    });
    if (result.status === "pending") {
      setError("Confirm this in the panel to finish.");
      return;
    }
    setSubmitted(true);
  }

  return (
    <div className="space-y-4" data-testid="session-resolution-view">
      <div>
        <div className="text-micro uppercase tracking-label text-text-dim">
          Post-session check-in
        </div>
        <h3 className="mt-1 font-serif text-xl text-text-primary">
          {block.title}
        </h3>
        <p className="mt-1 text-xs text-text-muted">
          {timeRangeOf(block)} · {meta(block)}
        </p>
      </div>

      {resolved ? (
        <FeedbackSummary feedback={payload.feedback} />
      ) : canInvoke ? (
        <SessionFeedbackForm
          blockId={block.id}
          blockStatus="planned"
          mode="resolution"
          tasks={block.tasks}
          onSubmit={handleSubmit}
        />
      ) : (
        <p className="text-sm italic text-text-dim">
          This check-in isn&apos;t available right now.
        </p>
      )}
      {error && <p className="text-xs text-accent-red">{error}</p>}
    </div>
  );
}
