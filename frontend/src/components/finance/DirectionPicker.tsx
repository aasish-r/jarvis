import { Button } from "../../ui";
import type { FinanceTransactionDirection } from "../../types/finance";
import { DIRECTION_LABELS, DIRECTIONS } from "./ledger";

interface Props {
  value: FinanceTransactionDirection;
  onChange(next: FinanceTransactionDirection): void;
  label?: string;
}

/** The one transaction-type control: Expense · Refund · Income · Transfer · Investment. */
export function DirectionPicker({ value, onChange, label = "Type" }: Props) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1">
      {DIRECTIONS.map((direction) => (
        <Button
          key={direction}
          size="sm"
          role="radio"
          aria-checked={value === direction}
          variant={value === direction ? "primary" : "ghost"}
          onClick={() => onChange(direction)}
        >
          {DIRECTION_LABELS[direction]}
        </Button>
      ))}
    </div>
  );
}
