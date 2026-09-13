import { useState } from "react";
import {
  SessionFeedbackForm,
  type SessionResolutionSubmission,
} from "../components/SessionFeedbackForm";
import type {
  SessionMissedReason,
  SessionFeedbackOut,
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
  status: string;
  notes: string | null;
}

export interface SessionResolutionPayload extends Record<string, unknown> {
  block: SessionResolutionBlock;
  feedback?: SessionFeedbackOut | null;
}

const MISSED_REASON_LABELS: Record<SessionMissedReason, string> = {
  tired: "Tired",
  interrupted: "Interrupted",
  avoiding: "Avoiding",
  unclear_what_to_do: "Unclear what to do",
  chose_something_else: "Chose something else",
};

function timeRange(block: SessionResolutionBlock): string {
  const start = block.starts_at.slice(11, 16);
  const end = block.ends_at ? block.ends_at.slice(11, 16) : null;
  return end ? `${start} – ${end}` : start;
}

function meta(block: SessionResolutionBlock): string {
  const parts = [block.block_type.replace(/_/g, " ")];
  if (block.effort_category) {
    parts.push(block.effort_category.replace(/_/g, " "));
  }
  return parts.join(" · ");
}

function FeedbackSummary({
  missed,
  feedback,
}: {
  missed: boolean;
  feedback: SessionResolutionPayload["feedback"];
}) {
  const reason = feedback?.missed_reason ?? null;
  return (
    <div className="space-y-2" data-testid="session-resolution-saved">
      <p className="text-sm text-text-primary">
        {missed ? "Marked missed" : "Marked done"}
        {reason ? ` · ${MISSED_REASON_LABELS[reason]}` : ""}.
      </p>
      {!missed && (
        <p className="text-xs text-text-muted">
          Focus {feedback?.focus_rating ?? "–"} / 5 · Work{" "}
          {feedback?.work_rating ?? "–"} / 5
        </p>
      )}
      {feedback?.note && (
        <p className="text-xs italic text-text-muted">“{feedback.note}”</p>
      )}
    </div>
  );
}

/**
 * The session-resolution Pane: mark a focus or task session done or missed from
 * the Conversation. The write is a single allowlisted action that runs through
 * the trust spine, so the component stays presentational and this flow has no
 * drill-down route.
 */
export function SessionResolutionView({
  payload,
  componentId,
  actions,
}: ViewComponentProps<SessionResolutionPayload>) {
  const viewActions = useViewActions();
  const block = payload.block;
  const canInvoke = Boolean(componentId && viewActions && actions?.resolve);
  const [outcome, setOutcome] = useState<"done" | "missed" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const alreadyResolved =
    block.status === "done" || block.status === "missed";
  const resolved = outcome !== null || (alreadyResolved && payload.feedback != null);
  const missed = outcome === "missed" || (outcome === null && block.status === "missed");

  async function handleSubmit(submission: SessionResolutionSubmission) {
    if (!viewActions || !componentId || !actions?.resolve) return;
    setError(null);
    const result = await viewActions.invokeAction(componentId, "resolve", {
      block_id: block.id,
      outcome: submission.outcome,
      focus_rating: submission.focus_rating,
      work_rating: submission.work_rating,
      missed_reason: submission.missed_reason,
      note: submission.note,
    });
    if (result.status === "blocked") {
      setError(result.message || "That action is unavailable right now.");
      return;
    }
    if (result.status === "pending") {
      setError("Confirm this in the panel to finish.");
      return;
    }
    setOutcome(submission.outcome);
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
          {timeRange(block)} · {meta(block)}
        </p>
      </div>

      {resolved ? (
        <FeedbackSummary missed={missed} feedback={payload.feedback} />
      ) : canInvoke ? (
        <SessionFeedbackForm
          blockId={block.id}
          blockStatus="planned"
          mode="resolution"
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
