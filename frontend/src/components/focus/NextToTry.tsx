import type { FocusNext } from "../../types/coaching";
import { Button, Card, EmptyState, SectionLabel, Text } from "../../ui";

interface Props {
  data: FocusNext | null | undefined;
  busy: boolean;
  onMakeChange(patternId: string): void;
  onAskJarvis(statement: string): void;
}

/** A pause-theme pattern is sampled in answers at the pause; the others in blocks. */
function sampleUnit(kind: string, size: number): string {
  if (kind === "pause_theme") return size === 1 ? "answer" : "answers";
  return size === 1 ? "block" : "blocks";
}

/** Exactly one pattern, stated with its sample size, with one proposed change (AC13). */
export function NextToTry({ data, busy, onMakeChange, onAskJarvis }: Props) {
  const pattern = data?.pattern ?? null;
  return (
    <Card
      as="section"
      aria-label="Next to try"
      variant="ai"
      data-testid="focus-next"
    >
      <SectionLabel as="h2">Next to try</SectionLabel>
      {!pattern ? (
        <EmptyState className="mt-2">
          No pattern yet. It takes about two weeks of focus to see one.
        </EmptyState>
      ) : (
        <div className="mt-2 space-y-2">
          <Text variant="body" className="block">
            {pattern.statement}{" "}
            <Text variant="muted" className="tabular-nums">
              ({pattern.sample_size}{" "}
              {sampleUnit(pattern.source.kind, pattern.sample_size)})
            </Text>
          </Text>
          <Text variant="prose" tone="primary" className="block">
            {pattern.proposed_change}
          </Text>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="gold"
              size="sm"
              loading={busy}
              onClick={() => onMakeChange(pattern.id)}
            >
              Make this next week&apos;s change
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => onAskJarvis(pattern.statement)}
            >
              Ask Jarvis
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
