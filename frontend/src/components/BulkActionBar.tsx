import { useRef, useState } from "react";
import { addDays, todayLocalIso } from "../lib/dates";
import type { LifeArea } from "../types/api";
import { Button, MenuItem, Popover } from "../ui";

type MenuId = "priority" | "lifeArea" | "reschedule" | "defer";

const PRIORITIES = [1, 2, 3, 4, 5] as const;

const LIFE_AREAS: { value: LifeArea; label: string }[] = [
  { value: "work", label: "Work" },
  { value: "personal", label: "Personal" },
];

function datePresets(): { label: string; date: string }[] {
  const today = todayLocalIso();
  return [
    { label: "Today", date: today },
    { label: "Tomorrow", date: addDays(today, 1) },
    { label: "In a week", date: addDays(today, 7) },
  ];
}

interface Props {
  /** How many tasks are selected; the bar shows this live. */
  count: number;
  /** True while a bulk write is in flight, disabling every verb. */
  busy?: boolean;
  /**
   * A line shown under the verbs, e.g. the destructive confirmation prompt or
   * the reason a blocked delete was refused.
   */
  notice?: string | null;
  onComplete: () => void;
  onPriority: (priority: number) => void;
  onLifeArea: (area: LifeArea) => void;
  onReschedule: (date: string) => void;
  onDefer: (date: string) => void;
  onDelete: () => void;
  onClear: () => void;
}

/**
 * The floating bulk action bar for a non-empty task selection. Dark, anchored
 * bottom-center on wide screens and full-width on mobile (where the Board is
 * hidden and Week is the selection surface). Purely presentational: the page
 * owns the selection and routes each verb to the shared bulk Capabilities. The
 * value verbs open a small menu so the value is chosen before invoking.
 */
export function BulkActionBar({
  count,
  busy = false,
  notice = null,
  onComplete,
  onPriority,
  onLifeArea,
  onReschedule,
  onDefer,
  onDelete,
  onClear,
}: Props) {
  const [menu, setMenu] = useState<MenuId | null>(null);
  const priorityRef = useRef<HTMLButtonElement>(null);
  const lifeAreaRef = useRef<HTMLButtonElement>(null);
  const rescheduleRef = useRef<HTMLButtonElement>(null);
  const deferRef = useRef<HTMLButtonElement>(null);

  const presets = datePresets();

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
        <span
          aria-live="polite"
          className="mr-1 whitespace-nowrap px-1 text-label text-text-oncard-dark"
        >
          {count} selected
        </span>
        <Button
          variant="on-dark"
          size="sm"
          disabled={busy}
          onClick={onComplete}
        >
          Complete
        </Button>
        <Button
          ref={rescheduleRef}
          variant="on-dark"
          size="sm"
          disabled={busy}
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
          {presets.map((preset) => (
            <MenuItem
              key={preset.label}
              onClick={() => {
                close();
                onReschedule(preset.date);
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
          disabled={busy}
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
          {presets.map((preset) => (
            <MenuItem
              key={preset.label}
              onClick={() => {
                close();
                onDefer(preset.date);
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
          disabled={busy}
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
                onPriority(priority);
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
          disabled={busy}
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
                onLifeArea(area.value);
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
          disabled={busy}
          onClick={onDelete}
        >
          Delete
        </Button>
        <span aria-hidden className="mx-1 h-5 w-px bg-text-oncard-dark/20" />
        <Button
          variant="on-dark"
          size="sm"
          aria-label="Clear selection"
          disabled={busy}
          onClick={onClear}
        >
          ✕
        </Button>
      </div>
      {notice && (
        <p
          role="status"
          className="rounded-md bg-bg-card px-2 py-1 text-label text-text-secondary shadow-floating"
        >
          {notice}
        </p>
      )}
    </div>
  );
}
