import { useRef, useState, type ReactNode } from "react";
import { Button, Chip, IconButton, MenuItem, Popover, Text } from "../ui";

export interface ActiveTaskFilter {
  /** Stable identity for React keys. */
  key: string;
  /** Human label shown in the summary chip. */
  label: string;
  onRemove: () => void;
}

const PRIORITY_OPTIONS = [1, 2, 3, 4, 5] as const;

interface Props {
  /** Selected priority (1 highest – 5 lowest), or null for any. */
  priority: number | null;
  onPriorityChange: (priority: number | null) => void;
  /** How many tasks the current view is showing. */
  shown: number;
  /** Count for the view before the priority filter, or null when absent. */
  total: number | null;
  /** Every active filter, each rendered as a removable summary chip. */
  activeFilters?: ActiveTaskFilter[];
  /** Reused controls (goal select, life-area chips) rendered beside priority. */
  children?: ReactNode;
}

/**
 * The one filter bar shared by the Week and Board task views. Owns the priority
 * control, the removable active-filter summary, and the result count; the
 * goal and life-area controls are passed in as children so there is only ever
 * one of each on the page.
 */
export function TaskFilterBar({
  priority,
  onPriorityChange,
  shown,
  total,
  activeFilters = [],
  children,
}: Props) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);

  const priorityLabel = priority ? `Priority: P${priority}` : "Priority";
  const countLabel =
    total === null ? `Showing ${shown}` : `Showing ${shown} of ${total}`;

  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border-default bg-bg-card px-3 py-2.5">
        <Button
          ref={anchorRef}
          variant="ghost"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          {priorityLabel}
        </Button>
        <Popover
          open={open}
          onClose={() => setOpen(false)}
          anchorRef={anchorRef}
          width={160}
        >
          <MenuItem
            active={priority === null}
            onClick={() => {
              onPriorityChange(null);
              setOpen(false);
            }}
          >
            Any priority
          </MenuItem>
          {PRIORITY_OPTIONS.map((value) => (
            <MenuItem
              key={value}
              active={priority === value}
              onClick={() => {
                onPriorityChange(value);
                setOpen(false);
              }}
            >
              P{value}
            </MenuItem>
          ))}
        </Popover>
        {children}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Text variant="label">{countLabel}</Text>
        {activeFilters.map((filter) => (
          <Chip key={filter.key} variant="neutral" size="sm">
            {filter.label}
            <IconButton
              label={`Remove ${filter.label}`}
              className="h-4 w-4"
              onClick={filter.onRemove}
            >
              ✕
            </IconButton>
          </Chip>
        ))}
      </div>
    </div>
  );
}
