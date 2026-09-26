import { useRef, useState } from "react";
import { addDays, todayLocalIso } from "../lib/dates";
import type { LifeArea } from "../types/api";
import { Button, MenuItem, Popover } from "../ui";

export type BulkVerb =
  | "complete"
  | "reschedule"
  | "defer"
  | "priority"
  | "life_area"
  | "delete";

type MenuId = "priority" | "lifeArea" | "reschedule" | "defer";

const PRIORITIES = [1, 2, 3, 4, 5] as const;

const LIFE_AREAS: { value: LifeArea; label: string }[] = [
  { value: "work", label: "Work" },
  { value: "personal", label: "Personal" },
];

/** A menu option's label and the value the verb emits. */
interface Preset {
  label: string;
  value: string | null;
}

/** Reschedule picks a specific planned date. */
function reschedulePresets(): Preset[] {
  const today = todayLocalIso();
  return [
    { label: "Today", value: today },
    { label: "Tomorrow", value: addDays(today, 1) },
    { label: "Next week", value: addDays(today, 7) },
  ];
}

/**
 * Defer pushes the work back rather than planning it: Backlog drops the date
 * entirely, which is the option Reschedule deliberately does not offer.
 */
function deferPresets(): Preset[] {
  const today = todayLocalIso();
  return [
    { label: "Backlog", value: null },
    { label: "Tomorrow", value: addDays(today, 1) },
    { label: "Next week", value: addDays(today, 7) },
  ];
}

interface Props {
  /** How many tasks are ticked; the bar shows this live. */
  selectedCount: number;
  /** How many tasks the current Task Filter matches; null when unknown. */
  matchCount: number | null;
  /** Switch scope to the current filter by clearing the ticked tasks. */
  onActOnAll: () => void;
  /** Invoke one verb, optionally carrying its value. */
  onAction: (verb: BulkVerb, value?: string | number | null) => void;
  /** Drop the ticked selection. */
  onClear: () => void;
}

/**
 * The floating bulk action bar for the Tasks screen. Dark, anchored
 * bottom-center on wide screens and full-width on mobile (where the Board is
 * hidden and Week is the selection surface). The verbs follow the scope: the
 * ticked tasks when any are selected, otherwise the current Task Filter (all
 * matching). The leading control names that scope — a scope switch back to the
 * filter while tasks are ticked, and a plain label once already there. Purely
 * presentational: the page owns the selection and routes each verb to the shared
 * bulk Capabilities. Value verbs open a small menu so the value is chosen before
 * invoking.
 */
export function BulkActionBar({
  selectedCount,
  matchCount,
  onActOnAll,
  onAction,
  onClear,
}: Props) {
  const [menu, setMenu] = useState<MenuId | null>(null);
  const rescheduleRef = useRef<HTMLButtonElement>(null);
  const deferRef = useRef<HTMLButtonElement>(null);
  const priorityRef = useRef<HTMLButtonElement>(null);
  const lifeAreaRef = useRef<HTMLButtonElement>(null);

  const reschedules = reschedulePresets();
  const defers = deferPresets();

  function close() {
    setMenu(null);
  }

  return (
    <div className="fixed bottom-4 left-2 right-2 z-40 flex flex-col items-center gap-1 sm:left-1/2 sm:right-auto sm:-translate-x-1/2">
      <div
        role="toolbar"
        aria-label="Bulk actions"
        className="flex w-full flex-wrap items-center justify-center gap-1 rounded-lg bg-bg-button-primary px-2 py-2 text-text-oncard-dark shadow-floating sm:w-auto sm:flex-nowrap sm:px-3"
      >
        {selectedCount > 0 ? (
          <>
            <Button
              variant="gold-outline"
              size="sm"
              disabled={matchCount === null || matchCount === 0}
              onClick={onActOnAll}
            >
              Act on all {matchCount ?? 0} matching
            </Button>
            <span
              aria-live="polite"
              className="mx-1 whitespace-nowrap px-1 text-label text-text-oncard-dark"
            >
              {selectedCount} selected
            </span>
          </>
        ) : (
          <span className="mx-1 whitespace-nowrap px-1 text-label text-text-oncard-dark">
            All {matchCount ?? 0} matching
          </span>
        )}
        <Button
          variant="on-dark"
          size="sm"
          onClick={() => onAction("complete")}
        >
          Complete
        </Button>
        <Button
          ref={rescheduleRef}
          variant="on-dark"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={menu === "reschedule"}
          onClick={() => setMenu(menu === "reschedule" ? null : "reschedule")}
        >
          Reschedule
        </Button>
        <Popover
          open={menu === "reschedule"}
          onClose={close}
          anchorRef={rescheduleRef}
          width={160}
        >
          {reschedules.map((preset) => (
            <MenuItem
              key={preset.label}
              onClick={() => {
                close();
                onAction("reschedule", preset.value);
              }}
            >
              {preset.label}
            </MenuItem>
          ))}
        </Popover>
        <Button
          ref={deferRef}
          variant="on-dark"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={menu === "defer"}
          onClick={() => setMenu(menu === "defer" ? null : "defer")}
        >
          Defer
        </Button>
        <Popover
          open={menu === "defer"}
          onClose={close}
          anchorRef={deferRef}
          width={160}
        >
          {defers.map((preset) => (
            <MenuItem
              key={preset.label}
              onClick={() => {
                close();
                onAction("defer", preset.value);
              }}
            >
              {preset.label}
            </MenuItem>
          ))}
        </Popover>
        <Button
          ref={priorityRef}
          variant="on-dark"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={menu === "priority"}
          onClick={() => setMenu(menu === "priority" ? null : "priority")}
        >
          Priority
        </Button>
        <Popover
          open={menu === "priority"}
          onClose={close}
          anchorRef={priorityRef}
          width={160}
        >
          {PRIORITIES.map((priority) => (
            <MenuItem
              key={priority}
              onClick={() => {
                close();
                onAction("priority", priority);
              }}
            >
              P{priority}
            </MenuItem>
          ))}
        </Popover>
        <Button
          ref={lifeAreaRef}
          variant="on-dark"
          size="sm"
          aria-haspopup="menu"
          aria-expanded={menu === "lifeArea"}
          onClick={() => setMenu(menu === "lifeArea" ? null : "lifeArea")}
        >
          Life area
        </Button>
        <Popover
          open={menu === "lifeArea"}
          onClose={close}
          anchorRef={lifeAreaRef}
          width={160}
        >
          {LIFE_AREAS.map((area) => (
            <MenuItem
              key={area.value}
              onClick={() => {
                close();
                onAction("life_area", area.value);
              }}
            >
              {area.label}
            </MenuItem>
          ))}
        </Popover>
        <span aria-hidden className="mx-1 h-5 w-px bg-text-oncard-dark/20" />
        <Button
          variant="on-dark-danger"
          size="sm"
          onClick={() => onAction("delete")}
        >
          Delete
        </Button>
        <span aria-hidden className="mx-1 h-5 w-px bg-text-oncard-dark/20" />
        <Button
          variant="on-dark"
          size="sm"
          aria-label="Clear selection"
          onClick={onClear}
        >
          ✕
        </Button>
      </div>
    </div>
  );
}
