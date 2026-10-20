import { useState } from "react";
import type { CoachingReason, DayItem } from "../types/coaching";
import { useDayReview, useDisposition } from "../hooks/useCoaching";
import { reasonSpec } from "../lib/coachingReasons";
import { Button, Card, Heading, SectionLabel, Text } from "../ui";
import { ReasonSheet } from "./ReasonSheet";

/**
 * Close the day (#182): every unfinished item gets done / moved / dropped with
 * a reason, so nothing carries over silently.
 *
 * The card only offers what the server says is unresolved. It never marks a
 * block done locally — the server holds the state and the reason.
 */
export function DayClose({ date }: { date?: string }) {
  const { data } = useDayReview(date);
  const disposition = useDisposition();
  const [reasonFor, setReasonFor] = useState<{
    item: DayItem;
    outcome: "moved" | "dropped";
  } | null>(null);

  if (!data) return null;
  const unresolved = data.items.filter((item) => !item.disposition);
  // A closed day is quiet: no card, no "all done" banner.
  if (unresolved.length === 0) return null;

  function done(item: DayItem) {
    disposition.mutate({
      ref_type: item.ref_type,
      ref_id: item.ref_id,
      outcome: "done",
    });
  }

  function confirmReason(reason: CoachingReason, note?: string) {
    if (!reasonFor) return;
    disposition.mutate({
      ref_type: reasonFor.item.ref_type,
      ref_id: reasonFor.item.ref_id,
      outcome: reasonFor.outcome,
      reason,
      note,
      client_action_id: `${reasonFor.item.ref_type}:${reasonFor.item.ref_id}:${reasonFor.outcome}`,
    });
    setReasonFor(null);
  }

  return (
    <Card as="section" padding="md" aria-labelledby="coach-day-close-heading">
      <SectionLabel>Close the day</SectionLabel>
      <Heading id="coach-day-close-heading" variant="section" className="mt-1">
        {`${unresolved.length} still open`}
      </Heading>
      <Text as="p" variant="muted" className="mt-1">
        {data.plan_vs_actual.label} — measured calendar overlap, not attention.
      </Text>
      <div className="mt-3 space-y-3">
        {data.items.map((item) => (
          <div
            key={`${item.ref_type}:${item.ref_id}`}
            className="border-t border-border-subtle pt-3 first:border-t-0 first:pt-0"
          >
            <Text as="p" variant="body-strong">
              {item.title}
            </Text>
            <Text as="p" variant="muted">
              {item.status}
              {item.minutes ? ` · ${item.minutes} min` : ""}
            </Text>
            {item.disposition ? (
              <Text as="p" variant="muted" className="mt-1">
                {item.disposition.status}
                {item.disposition.reason
                  ? ` — ${reasonSpec(item.disposition.reason).label}`
                  : ""}
              </Text>
            ) : (
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="gold-outline"
                  onClick={() => done(item)}
                  disabled={disposition.isPending}
                >
                  Done
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setReasonFor({ item, outcome: "moved" })}
                  disabled={disposition.isPending}
                >
                  Moved
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setReasonFor({ item, outcome: "dropped" })}
                  disabled={disposition.isPending}
                >
                  Dropped
                </Button>
              </div>
            )}
          </div>
        ))}
      </div>
      <ReasonSheet
        open={reasonFor !== null}
        title={
          reasonFor?.outcome === "moved"
            ? "Where did it move to?"
            : "Why is it dropped?"
        }
        pending={disposition.isPending}
        onCancel={() => setReasonFor(null)}
        onConfirm={confirmReason}
      />
    </Card>
  );
}
