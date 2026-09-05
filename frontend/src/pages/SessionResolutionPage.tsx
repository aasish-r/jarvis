import { Link, useParams, useSearchParams } from "react-router-dom";
import { useDayPlan } from "../hooks/useDayPlan";
import { todayLocalIso } from "../lib/dates";
import { SessionFeedbackForm } from "../components/SessionFeedbackForm";
import { useState } from "react";
import type { SessionFeedbackOut, SessionMissedReason } from "../types/api";

function isDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value);
}

function formatTimeRange(startsAt: string, endsAt: string): string {
  return `${startsAt.slice(11, 16)} - ${endsAt.slice(11, 16)}`;
}

function missedReasonLabel(
  reason: SessionMissedReason | null | undefined,
): string {
  if (!reason) return "Missed";
  return {
    tired: "Tired",
    interrupted: "Interrupted",
    avoiding: "Avoiding",
    unclear_what_to_do: "Unclear what to do",
    chose_something_else: "Chose something else",
  }[reason];
}

export function SessionResolutionPage() {
  const { blockId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const [saved, setSaved] = useState<SessionFeedbackOut | null>(null);

  const requestedDate = searchParams.get("date");
  const selectedDate =
    requestedDate && isDate(requestedDate) ? requestedDate : todayLocalIso();
  const { dayPlan, loading, error } = useDayPlan(selectedDate);
  const block =
    dayPlan?.scheduled_blocks.find((item) => item.id === blockId) ?? null;

  if (loading) {
    return (
      <div className="mx-auto max-w-3xl px-6 py-8">
        <p className="text-sm text-text-muted">Loading session...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-3xl px-6 py-8">
        <h1 className="font-serif text-[24px] font-normal text-text-primary">
          Session check-in
        </h1>
        <p className="mt-2 text-sm text-text-muted">
          Could not load the session.
        </p>
        <Link
          to="/planner"
          className="mt-4 inline-block text-xs text-accent-gold hover:underline"
        >
          Back to planner
        </Link>
      </div>
    );
  }

  if (!block) {
    return (
      <div className="mx-auto max-w-3xl px-6 py-8">
        <h1 className="font-serif text-[24px] font-normal text-text-primary">
          Session check-in
        </h1>
        <p className="mt-2 text-sm text-text-muted">
          No session was found for this deep-link date.
        </p>
        <Link
          to={`/planner?date=${selectedDate}`}
          className="mt-4 inline-block text-xs text-accent-gold hover:underline"
        >
          Back to planner
        </Link>
      </div>
    );
  }

  if (saved) {
    return (
      <div className="mx-auto max-w-3xl px-6 py-8">
        <div className="rounded-2xl border border-border-default bg-bg-card p-5 shadow-sm">
          <div className="text-[9px] uppercase tracking-[0.14em] text-text-dim">
            Session saved
          </div>
          <h1 className="mt-2 font-serif text-[24px] font-normal text-text-primary">
            {block.title}
          </h1>
          <p className="mt-2 text-sm text-text-muted">
            {saved.missed_reason
              ? missedReasonLabel(saved.missed_reason)
              : "Done"}{" "}
            recorded.
          </p>
          <Link
            to={`/planner?date=${selectedDate}`}
            className="mt-4 inline-block rounded-md bg-bg-button-primary px-3 py-1.5 text-sm text-text-oncard-dark"
          >
            Back to planner
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl px-6 py-8">
      <div className="mb-5">
        <div className="text-[9px] uppercase tracking-[0.18em] text-text-dim">
          Post-session check-in
        </div>
        <h1 className="mt-2 font-serif text-[28px] font-normal text-text-primary leading-[1.15]">
          {block.title}
        </h1>
        <p className="mt-2 text-sm text-text-muted">
          {formatTimeRange(block.starts_at, block.ends_at ?? block.starts_at)} · {block.block_type}
          {block.effort_category
            ? ` · ${block.effort_category.replaceAll("_", " ")}`
            : ""}
        </p>
      </div>

      <div className="mb-4 rounded-2xl border border-border-subtle bg-bg-card px-4 py-3 text-sm text-text-secondary shadow-sm">
        Mark the outcome first. Then add the shortest useful reflection.
      </div>

      <SessionFeedbackForm
        blockId={block.id}
        blockStatus={block.status}
        onSaved={(feedback) => setSaved(feedback)}
      />
    </div>
  );
}
