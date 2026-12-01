import {
  Button,
  Card,
  EmptyState,
  OptionRow,
  ProgressBar,
  SectionLabel,
  Text,
} from "../../ui";
import { formatInr, formatShortDate, formatTripLabel } from "../../lib/money";
import type { FinanceMonth } from "../../types/finance";
import { NO_HEAD } from "./ledger";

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
    <Card data-testid="money-where" padding="md" className="@container">
      <SectionLabel>Where it went</SectionLabel>
      {heads.length === 0 ? (
        <EmptyState className="mt-3">No spending this month yet.</EmptyState>
      ) : (
        <ul className="mt-2 grid grid-cols-1 gap-x-6 gap-y-0.5 @xl:grid-cols-2">
          {heads.map((head) => {
            // "Not sorted yet" filters to rows with no Head (`head_id=none`).
            const filterId = head.head_id ?? NO_HEAD;
            const selected = selectedHeadId === filterId;
            return (
              <li key={filterId}>
                <OptionRow
                  variant="flush"
                  selected={selected}
                  aria-pressed={selected}
                  onClick={() => onSelectHead(selected ? null : filterId)}
                >
                  <span className="flex w-full items-baseline justify-between gap-3">
                    <Text
                      variant={head.head_id === null ? "dim" : "body"}
                      className="min-w-0 truncate"
                    >
                      {head.name}
                    </Text>
                    <Text
                      variant="body"
                      className="shrink-0 whitespace-nowrap tabular-nums"
                    >
                      {formatInr(head.spent_minor)}
                    </Text>
                  </span>
                  <ProgressBar
                    value={(Math.abs(head.spent_minor) / maxValue) * 100}
                    label={`${head.name} share`}
                    className="mt-1"
                  />
                </OptionRow>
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
                {formatTripLabel(tag.tag, tag.first_on, tag.last_on) ??
                  `#${tag.tag}`}{" "}
                · {formatInr(tag.spent_minor)}
              </Button>
            ))}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
