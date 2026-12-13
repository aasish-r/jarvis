import { Button, Card, Text } from "../../ui";
import type { FinanceOccasion } from "../../types/finance";

interface Props {
  occasion: FinanceOccasion;
  /** Puts the reference in the Jarvis box and opens the rail. */
  onNameIt(occasion: FinanceOccasion): void;
  /** Hides the card for that day (with an Undo toast). */
  onNotTogether(occasion: FinanceOccasion): void;
}

/**
 * "5 payments on Sat 12 Dec evening, one occasion?" A derived question: the
 * owner answers it by telling Jarvis (Name it) or by saying it was nothing
 * (Not together). No stored question, no new screen.
 */
export function OccasionCard({ occasion, onNameIt, onNotTogether }: Props) {
  return (
    <Card padding="sm" data-testid="money-occasion-card">
      <Text variant="body" className="font-medium">
        {occasion.question}
      </Text>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button size="sm" onClick={() => onNameIt(occasion)}>
          Name it
        </Button>
        <Button
          size="sm"
          variant="secondary"
          onClick={() => onNotTogether(occasion)}
        >
          Not together
        </Button>
      </div>
    </Card>
  );
}
