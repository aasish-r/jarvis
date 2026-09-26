import { useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  DUE_PRESET_LABELS,
  DUE_PRESETS,
  SCHEDULED_PRESET_LABELS,
  SCHEDULED_PRESETS,
  type DuePreset,
  type ScheduledPreset,
} from "../lib/taskFilters";
import {
  Button,
  Chip,
  IconButton,
  Input,
  MenuItem,
  Popover,
  Spinner,
  Text,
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
  /** Selected due-window shortcut, or null for any. */
  due: DuePreset | null;
  onDueChange: (due: DuePreset | null) => void;
  /** Selected scheduled-window shortcut, or null for any. */
  scheduled: ScheduledPreset | null;
  onScheduledChange: (scheduled: ScheduledPreset | null) => void;
  /** The raw search term; the page owns debouncing the request. */
  search: string;
  onSearchChange: (search: string) => void;
  /** Parse the current search text into structured filters (button or Enter). */
  onSearchSubmit?: (text: string) => void;
  /** True while the sentence is being interpreted. */
  parsing?: boolean;
  /** True once a sentence has been submitted, so the trigger reads "Re-ask". */
  interpreted?: boolean;
  /** How many tasks the current view is showing. */
  shown: number;
  /** Count for the view before the filters, or null when absent. */
  total: number | null;
  /** Every active filter, each rendered as a removable summary chip. */
  activeFilters?: ActiveTaskFilter[];
  /** Reused controls (goal select, life-area chips) rendered beside priority. */
  children?: ReactNode;
  /** A control pinned to the end of the bar, e.g. the Select toggle. */
  trailing?: ReactNode;
}

/**
 * The one filter bar shared by the Week and Board task views. Owns the search,
 * priority, and due controls plus the removable active-filter summary and the
 * result count; the goal and life-area controls are passed in as children so
 * there is only ever one of each on the page.
 */
export function TaskFilterBar({
  priority,
  onPriorityChange,
  due,
  onDueChange,
  scheduled,
  onScheduledChange,
  search,
  onSearchChange,
  onSearchSubmit,
  parsing = false,
  interpreted = false,
  shown,
  total,
  activeFilters = [],
  children,
  trailing,
}: Props) {
  const [priorityOpen, setPriorityOpen] = useState(false);
  const [dueOpen, setDueOpen] = useState(false);
  const [scheduledOpen, setScheduledOpen] = useState(false);
  const priorityRef = useRef<HTMLButtonElement>(null);
  const dueRef = useRef<HTMLButtonElement>(null);
  const scheduledRef = useRef<HTMLButtonElement>(null);

  const priorityLabel = priority ? `Priority: P${priority}` : "Priority";
  const dueLabel = due ? DUE_PRESET_LABELS[due] : "Due";
  const scheduledLabel = scheduled
    ? SCHEDULED_PRESET_LABELS[scheduled]
    : "Scheduled";
  const countLabel =
    total === null ? `Showing ${shown}` : `Showing ${shown} of ${total}`;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSearchSubmit?.(search);
  }

  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border-default bg-bg-card px-3 py-2.5">
        <form
          onSubmit={handleSubmit}
          className="flex min-w-56 flex-1 items-center gap-2"
        >
          <Input
            type="search"
            aria-label="Search tasks"
            placeholder="Search tasks…"
            value={search}
            onChange={(event) => onSearchChange(event.target.value)}
            className="flex-1"
          />
          <Button
            type="submit"
            variant="gold-outline"
            size="sm"
            loading={parsing}
          >
            {interpreted ? "✨ Re-ask" : "✨ Ask Jarvis"}
          </Button>
        </form>
        <Button
          ref={priorityRef}
          variant="ghost"
          size="sm"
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
        <Button
          ref={dueRef}
          variant="ghost"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={dueOpen}
          onClick={() => setDueOpen((value) => !value)}
        >
          {dueLabel}
        </Button>
        <Popover
          open={dueOpen}
          onClose={() => setDueOpen(false)}
          anchorRef={dueRef}
          width={160}
        >
          <MenuItem
            active={due === null}
            onClick={() => {
              onDueChange(null);
              setDueOpen(false);
            }}
          >
            Any due date
          </MenuItem>
          {DUE_PRESETS.map((value) => (
            <MenuItem
              key={value}
              active={due === value}
              onClick={() => {
                onDueChange(value);
                setDueOpen(false);
              }}
            >
              {DUE_PRESET_LABELS[value]}
            </MenuItem>
          ))}
        </Popover>
        <Button
          ref={scheduledRef}
          variant="ghost"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={scheduledOpen}
          onClick={() => setScheduledOpen((value) => !value)}
        >
          {scheduledLabel}
        </Button>
        <Popover
          open={scheduledOpen}
          onClose={() => setScheduledOpen(false)}
          anchorRef={scheduledRef}
          width={180}
        >
          <MenuItem
            active={scheduled === null}
            onClick={() => {
              onScheduledChange(null);
              setScheduledOpen(false);
            }}
          >
            Any scheduled date
          </MenuItem>
          {SCHEDULED_PRESETS.map((value) => (
            <MenuItem
              key={value}
              active={scheduled === value}
              onClick={() => {
                onScheduledChange(value);
                setScheduledOpen(false);
              }}
            >
              {SCHEDULED_PRESET_LABELS[value]}
            </MenuItem>
          ))}
        </Popover>
        {trailing}
      </div>
      {parsing && (
        <div className="mt-2 flex items-center gap-2">
          <Spinner size="sm" />
          <Text variant="label">Understanding…</Text>
        </div>
      )}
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
