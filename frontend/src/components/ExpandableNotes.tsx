import { useState, type ReactNode } from "react";
import { Button } from "../ui";

/**
 * A newest-first list that shows its latest `limit` rows (3 by default) and
 * folds the rest behind "N earlier notes" (#576). The same control serves a
 * goal's progress notes and a condition's episode notes, so a long history does
 * not stack down the page. Expanding happens in place; "Show fewer" folds back.
 */
export function ExpandableNotes<T extends { id: string }>({
  items,
  renderItem,
  limit = 3,
  className,
}: {
  items: T[];
  renderItem: (item: T) => ReactNode;
  limit?: number;
  className?: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const hidden = Math.max(items.length - limit, 0);
  const shown = expanded ? items : items.slice(0, limit);
  return (
    <div className={className}>
      <ul className="flex flex-col gap-3">
        {shown.map((item) => (
          <li key={item.id}>{renderItem(item)}</li>
        ))}
      </ul>
      {hidden > 0 ? (
        <Button
          variant="text"
          size="sm"
          aria-expanded={expanded}
          onClick={() => setExpanded((open) => !open)}
        >
          {expanded
            ? "Show fewer"
            : `${hidden} earlier ${hidden === 1 ? "note" : "notes"}`}
        </Button>
      ) : null}
    </div>
  );
}
