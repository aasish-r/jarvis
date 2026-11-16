import {
  Button,
  Card,
  EmptyState,
  OptionRow,
  ProgressBar,
  SectionLabel,
  Text,
} from "../../ui";
import { formatInr, formatShortDate } from "../../lib/money";
import type { FinanceMonth } from "../../types/finance";

interface Props {
  month: FinanceMonth;
  selectedHeadId: string | null;
  selectedTag: string | null;
  onSelectHead(headId: string | null): void;
  onSelectTag(tag: string | null): void;
}

/**
 * Spending by Head for the month as bars that filter the feed, plus the tags
 * that cut across Heads (a trip, the car). Tapping the active bar or tag again
 * clears the filter.
 */
export function WhereItWent({
  month,
  selectedHeadId,
  selectedTag,
  onSelectHead,
  onSelectTag,
}: Props) {
  const heads = (month.by_head ?? [])
    .filter((head) => head.spent_minor !== 0)
    .sort((a, b) => b.spent_minor - a.spent_minor);
  const tags = month.top_tags ?? [];
  const maxValue = Math.max(
    1,
    ...heads.map((head) => Math.abs(head.spent_minor)),
  );

  return (
    <Card data-testid="money-where" padding="md">
      <SectionLabel>Where it went</SectionLabel>
      {heads.length === 0 ? (
        <EmptyState className="mt-3">No spending this month yet.</EmptyState>
      ) : (
        <ul className="mt-2 space-y-0.5">
          {heads.map((head) => {
            const bar = (
              <>
                <span className="flex w-full items-baseline justify-between gap-3">
                  <Text variant={head.head_id === null ? "dim" : "body"}>
                    {head.name}
                  </Text>
                  <Text variant="body" className="tabular-nums">
                    {formatInr(head.spent_minor)}
                  </Text>
                </span>
                <ProgressBar
                  value={(Math.abs(head.spent_minor) / maxValue) * 100}
                  label={`${head.name} share`}
                  className="mt-1"
                />
              </>
            );
            return (
              <li key={head.head_id ?? "unsorted"}>
                {head.head_id === null ? (
                  // "Not sorted yet" is a remainder, not a Head to drill into.
                  <div className="px-2 py-1.5">{bar}</div>
                ) : (
                  <OptionRow
                    variant="flush"
                    selected={selectedHeadId === head.head_id}
                    aria-pressed={selectedHeadId === head.head_id}
                    onClick={() =>
                      onSelectHead(
                        selectedHeadId === head.head_id ? null : head.head_id,
                      )
                    }
                  >
                    {bar}
                  </OptionRow>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {tags.length > 0 ? (
        <div className="mt-4">
          <SectionLabel>Tags</SectionLabel>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {tags.map((tag) => (
              <Button
                key={tag.tag}
                size="sm"
                variant={selectedTag === tag.tag ? "primary" : "ghost"}
                aria-pressed={selectedTag === tag.tag}
                title={`${formatShortDate(tag.first_on)} – ${formatShortDate(tag.last_on)}`}
                onClick={() =>
                  onSelectTag(selectedTag === tag.tag ? null : tag.tag)
                }
              >
                #{tag.tag} · {formatInr(tag.spent_minor)}
              </Button>
            ))}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
