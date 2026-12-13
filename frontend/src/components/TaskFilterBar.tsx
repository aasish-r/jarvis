import { useRef, useState, type ReactNode } from "react";
import type { TaskDatePreset } from "../lib/taskFilters";
import {
  Button,
  Chip,
  DateRangePicker,
  IconButton,
  MenuItem,
  Popover,
  Text,
  type DateRange,
} from "../ui";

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
  /** The due window; empty when no due filter is set. */
  due: DateRange;
  onDueChange: (range: DateRange) => void;
  /** The Due presets, resolved against the user's local clock by the page. */
  duePresets: TaskDatePreset[];
  /** The scheduled window; empty when no scheduled filter is set. */
  scheduled: DateRange;
  onScheduledChange: (range: DateRange) => void;
  /** The Scheduled presets, including the `Unscheduled` opt-out. */
  scheduledPresets: TaskDatePreset[];
  /** How many tasks the current view is showing. */
  shown: number;
  /** Count for the view before the filters, or null when absent. */
  total: number | null;
  /** Every active filter, each rendered as a removable summary chip. */
  activeFilters?: ActiveTaskFilter[];
  /** Clear every filter and the held sentence, without re-parsing. */
  onClearAll?: () => void;
  /** Reused controls (goal select, life-area chips) rendered beside priority. */
  children?: ReactNode;
}

/**
 * The one filter bar shared by the Week and Board task views: the filter
 * triggers, the active chips and the result count. Searching and bulk changes
 * are done by telling Jarvis in the rail, not here. The whole block sticks while the surface scrolls,
 * so narrowing is always one tap away.
 */
export function TaskFilterBar({
  priority,
  onPriorityChange,
  due,
  onDueChange,
  duePresets,
  scheduled,
  onScheduledChange,
  scheduledPresets,
  shown,
  total,
  activeFilters = [],
  onClearAll,
  children,
}: Props) {
  const [priorityOpen, setPriorityOpen] = useState(false);
  const priorityRef = useRef<HTMLButtonElement>(null);

  const priorityLabel = priority ? `Priority: P${priority}` : "Priority";
  const countLabel =
    total === null ? `Showing ${shown}` : `Showing ${shown} of ${total}`;

  return (
    <div className="sticky top-0 z-20 mb-4 border-b border-border-subtle bg-bg-page pb-2 pt-1">
      <div className="flex items-center gap-2 overflow-x-auto">
        <div className="flex shrink-0 items-center gap-2">
          <Button
            ref={priorityRef}
            variant={priority ? "gold-outline" : "ghost"}
            size="sm"
            className="shrink-0"
            aria-haspopup="menu"
            aria-expanded={priorityOpen}
            onClick={() => setPriorityOpen((value) => !value)}
          >
            {priorityLabel}
          </Button>
          <Popover
            open={priorityOpen}
            onClose={() => setPriorityOpen(false)}
            anchorRef={priorityRef}
            width={160}
          >
            <MenuItem
              active={priority === null}
              onClick={() => {
                onPriorityChange(null);
                setPriorityOpen(false);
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
                  setPriorityOpen(false);
                }}
              >
                P{value}
              </MenuItem>
            ))}
          </Popover>
          {children}
          <DateRangePicker
            label="Due"
            value={due}
            onChange={onDueChange}
            presets={duePresets}
            active={Boolean(due.after || due.before)}
          />
          <DateRangePicker
            label="Scheduled"
            value={scheduled}
            onChange={onScheduledChange}
            presets={scheduledPresets}
            active={Boolean(scheduled.after || scheduled.before)}
          />
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-2 pl-2">
          <Text variant="label">{countLabel}</Text>
          {onClearAll && (
            <Button variant="text" size="sm" onClick={onClearAll}>
              Clear all
            </Button>
          )}
        </div>
      </div>

      {activeFilters.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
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
      )}
    </div>
  );
}
