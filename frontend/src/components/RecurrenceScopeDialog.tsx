import { Modal } from "../ui";
import type { RecurrenceScope } from "../types/planner";

interface Props {
  open: boolean;
  action: "edit" | "delete";
  /** ISO date of the occurrence being changed, e.g. "2026-09-21". */
  occurrenceDate?: string;
  occurrenceTime?: string;
  onSelect: (scope: RecurrenceScope) => void;
  onClose: () => void;
}

function describeDate(date?: string, time?: string): string {
  if (!date) return "this slot";
  const parsed = new Date(`${date}T00:00:00`);
  const label = Number.isNaN(parsed.getTime())
    ? date
    : parsed.toLocaleDateString(undefined, {
        weekday: "short",
        day: "numeric",
        month: "short",
      });
  return time ? `${label} · ${time}` : label;
}

export function RecurrenceScopeDialog({
  open,
  action,
  occurrenceDate,
  occurrenceTime,
  onSelect,
  onClose,
}: Props) {
  const target = describeDate(occurrenceDate, occurrenceTime);
  const verb = action === "delete" ? "Delete" : "Change";
  const options: Array<{
    scope: RecurrenceScope;
    title: string;
    description: string;
  }> = [
    {
      scope: "this",
      title: "This slot",
      description: `${verb} only ${target}`,
    },
    {
      scope: "following",
      title: "This and following",
      description: `${verb} this and all later slots in the series`,
    },
    {
      scope: "all",
      title: "All slots",
      description: `${verb} the whole series, past and future`,
    },
  ];

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="sm"
      title={
        action === "delete" ? "Delete repeating slot" : "Edit repeating slot"
      }
    >
      <div className="space-y-1">
        {options.map((option) => (
          <button
            key={option.scope}
            type="button"
            data-testid={`scope-option-${option.scope}`}
            onClick={() => onSelect(option.scope)}
            className="block w-full rounded-md px-3 py-2 text-left transition-colors hover:bg-bg-chip"
          >
            <span className="block text-body-sm text-text-primary">
              {option.title}
            </span>
            <span className="mt-0.5 block text-micro text-text-dim">
              {option.description}
            </span>
          </button>
        ))}
      </div>
    </Modal>
  );
}
