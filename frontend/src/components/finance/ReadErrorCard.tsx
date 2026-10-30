import { Button, Card, SectionLabel, Text } from "../../ui";

interface Props {
  label: string;
  message: string;
  onRetry?(): void;
  testId?: string;
}

/** A quiet inline failure for a Money read, instead of an empty-looking card. */
export function ReadErrorCard({ label, message, onRetry, testId }: Props) {
  return (
    <Card data-testid={testId} padding="md">
      <SectionLabel>{label}</SectionLabel>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <Text variant="muted" role="alert">
          {message}
        </Text>
        {onRetry ? (
          <Button size="sm" variant="ghost" onClick={onRetry}>
            Try again
          </Button>
        ) : null}
      </div>
    </Card>
  );
}
