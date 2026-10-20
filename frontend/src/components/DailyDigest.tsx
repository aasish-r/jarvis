import { useState } from "react";
import type { CoachingReason, DigestItem } from "../types/coaching";
import { useDigest, useDigestAnswer } from "../hooks/useCoaching";
import { reasonSpec } from "../lib/coachingReasons";
import { Button, Card, Heading, SectionLabel, Text } from "../ui";
import { ReasonSheet } from "./ReasonSheet";

/**
 * The daily digest (#186): at most three observations, in one place, at journal
 * time. Each item is answerable with one tap plus a reason; anything
 * unanswered was already carried over once by the server.
 */
export function DailyDigest({ date }: { date?: string }) {
  const { data } = useDigest(date);
  const answer = useDigestAnswer();
  const [reasonFor, setReasonFor] = useState<{
    item: DigestItem;
    outcome: "moved" | "dropped";
  } | null>(null);

  if (!data || data.items.length === 0) return null;
  const pending = data.items.filter((item) => item.status === "pending");
  if (pending.length === 0 && data.items.every((item) => !item.answer_reason)) {
    return null;
  }

  function done(item: DigestItem) {
    answer.mutate({ itemId: item.id, outcome: "done" });
  }

  function confirmReason(reason: CoachingReason, note?: string) {
    if (!reasonFor) return;
    answer.mutate({
      itemId: reasonFor.item.id,
      outcome: reasonFor.outcome,
      reason,
      note,
    });
    setReasonFor(null);
  }

  return (
    <Card as="section" padding="lg" aria-labelledby="coach-digest-heading">
      <SectionLabel>Noticed today</SectionLabel>
      <Heading id="coach-digest-heading" variant="section" className="mt-1">
        What the day showed
      </Heading>
      <div className="mt-3 space-y-4">
        {data.items.map((item) => (
          <div
            key={item.id}
            className="border-t border-border-subtle pt-3 first:border-t-0 first:pt-0"
            data-testid={`digest-item-${item.id}`}
          >
            <Text as="p" variant="body">
              {item.statement}
            </Text>
            <Text as="p" variant="muted" className="mt-0.5">
              {item.question}
            </Text>
            {item.carried_from ? (
              <Text as="p" variant="dim" className="mt-1">
                Carried over from {item.carried_from}. This is its last day.
              </Text>
            ) : null}
            {item.status === "pending" ? (
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="gold-outline"
                  onClick={() => done(item)}
                  disabled={answer.isPending}
                >
                  Done
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setReasonFor({ item, outcome: "moved" })}
                  disabled={answer.isPending}
                >
                  Moved
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setReasonFor({ item, outcome: "dropped" })}
                  disabled={answer.isPending}
                >
                  Dropped
                </Button>
              </div>
            ) : item.answer_reason ? (
              <Text as="p" variant="muted" className="mt-2">
                {reasonSpec(item.answer_reason).label}
              </Text>
            ) : null}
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
        pending={answer.isPending}
        onCancel={() => setReasonFor(null)}
        onConfirm={confirmReason}
      />
    </Card>
  );
}
