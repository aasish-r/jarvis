import { useState } from "react";
import type { CoachingReason } from "../types/coaching";
import type { RecurrenceScope, TimeBlockOut } from "../types/planner";
import { useCancelSlot } from "../hooks/usePlannerSlots";
import { COACHING_REASONS } from "../lib/coachingReasons";
import { Banner, Button, Popover, SectionLabel, Text } from "../ui";

const SCOPE_OPTIONS: Array<{ scope: RecurrenceScope; label: string }> = [
  { scope: "this", label: "This slot" },
  { scope: "following", label: "This and following" },
  { scope: "all", label: "All slots" },
];

interface Props {
  block: TimeBlockOut;
  /** Viewport coordinates of the X this popover is anchored to. */
  x: number;
  y: number;
  /** Click-away or Escape. Writes nothing. */
  onDismiss(): void;
  /** The block was cancelled; the caller closes the surface it opened from. */
  onCommitted(): void;
}

function serverDetail(error: unknown): string {
  const detail = (
    error as { response?: { data?: { detail?: unknown } } } | undefined
  )?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  return "Couldn't cancel that slot. Try again.";
}

/**
 * The block's cancel gesture: one compact popover with an optional reason and —
 * for a recurring slot — the scope the cancellation applies to. Dismissing it
 * writes nothing; the single commit button cancels the block through the
 * planner route, which stores the reason on the block itself (there is no
 * disposition row).
 *
 * It is not a workflow: no outcome step, no Resolve button, no second surface.
 * The tick covers done; this covers dropped.
 */
export function CancelBlockPopover({
  block,
  x,
  y,
  onDismiss,
  onCommitted,
}: Props) {
  const cancel = useCancelSlot();
  const [reason, setReason] = useState<CoachingReason | null>(null);
  const [scope, setScope] = useState<RecurrenceScope>("this");
  const [error, setError] = useState<string | null>(null);
  const recurring = Boolean(block.series_id);

  async function commit() {
    setError(null);
    try {
      await cancel.mutateAsync({
        id: block.id,
        data: { reason: reason ?? undefined, scope },
      });
      onCommitted();
    } catch (writeError) {
      setError(serverDetail(writeError));
    }
  }

  return (
    <Popover
      open
      onClose={onDismiss}
      x={x}
      y={y}
      width={300}
      role="dialog"
      padded={false}
    >
      <div className="space-y-3 p-3" data-testid="cancel-popover">
        <div>
          <Text as="p" variant="body-strong">
            {block.title}
          </Text>
          <Text as="p" variant="dim">
            Why it didn&apos;t happen? Optional.
          </Text>
        </div>

        <div
          className="flex flex-wrap gap-1.5"
          role="group"
          aria-label="Reason"
        >
          {COACHING_REASONS.map((spec) => {
            const active = reason === spec.reason;
            return (
              <Button
                key={spec.reason}
                size="sm"
                variant={active ? "gold-outline" : "ghost"}
                aria-pressed={active}
                data-testid={`cancel-reason-${spec.reason}`}
                onClick={() => setReason(active ? null : spec.reason)}
              >
                {spec.label}
              </Button>
            );
          })}
        </div>

        {recurring && (
          <div>
            <SectionLabel as="div" className="mb-1">
              Applies to
            </SectionLabel>
            <div className="flex flex-wrap gap-1.5">
              {SCOPE_OPTIONS.map((option) => (
                <Button
                  key={option.scope}
                  size="sm"
                  variant={scope === option.scope ? "gold-outline" : "ghost"}
                  aria-pressed={scope === option.scope}
                  data-testid={`cancel-scope-${option.scope}`}
                  onClick={() => setScope(option.scope)}
                >
                  {option.label}
                </Button>
              ))}
            </div>
          </div>
        )}

        {error && (
          <Banner tone="danger">
            <Text as="p" variant="body">
              {error}
            </Text>
          </Banner>
        )}

        <div className="flex justify-end">
          <Button
            size="sm"
            variant="danger"
            loading={cancel.isPending}
            data-testid="cancel-submit"
            onClick={() => void commit()}
          >
            Drop it
          </Button>
        </div>
      </div>
    </Popover>
  );
}
