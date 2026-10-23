import { Button, SectionLabel, Text } from "../ui";

/**
 * The ephemeral coach line in the Conversation. It is deliberately distinct
 * from a normal assistant reply: a dashed warm edge and a "Coach" label mark it
 * as the coach speaking, not a persisted turn (#218 D1).
 */
export function CoachBubble({
  line,
  onReply,
  onDismiss,
}: {
  line: string;
  onReply(): void;
  onDismiss(): void;
}) {
  return (
    <div
      data-testid="coach-bubble"
      role="status"
      aria-live="polite"
      className="flex flex-col items-start"
    >
      <div className="max-w-[80%] rounded-lg border border-dashed border-accent-gold-soft bg-accent-gold-pale/40 px-4 py-2">
        <SectionLabel>Coach</SectionLabel>
        <Text as="p" variant="quote" className="mt-1">
          {line}
        </Text>
        <div className="mt-2 flex items-center gap-3">
          <Button variant="text" size="sm" onClick={onReply}>
            Reply in chat
          </Button>
          <Button variant="text" size="sm" onClick={onDismiss}>
            Dismiss coach line
          </Button>
        </div>
      </div>
    </div>
  );
}
