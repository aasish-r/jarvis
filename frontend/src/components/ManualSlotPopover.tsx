import { useCallback, useRef } from "react";
import type { GoalResponse } from "../types/goals";
import type { SlotCreateRequest, TaskSummaryOut } from "../types/planner";
import { Button, IconButton, useAnchoredPanel, useOutsidePress } from "../ui";
import { SlotFormFields } from "./SlotFormFields";
import { BLOCK_TYPES, useSlotForm } from "../hooks/useSlotForm";

const POPOVER_WIDTH = 280;
const POPOVER_INSET = 60;

interface Props {
  selectedDate: string;
  startTime: string;
  endTime: string;
  tasks: TaskSummaryOut[];
  goals: GoalResponse[];
  otherLinkedIds?: Set<string>;
  onCreate: (data: SlotCreateRequest) => void;
  onClose: () => void;
}

export function ManualSlotPopover({
  selectedDate,
  startTime: initialStartTime,
  endTime: initialEndTime,
  tasks,
  goals,
  otherLinkedIds,
  onCreate,
  onClose,
}: Props) {
  const form = useSlotForm({
    mode: "create",
    tasks,
    selectedDate,
    initialStartTime,
    initialEndTime,
    onCreate,
    onClose,
  });

  // Anchored to the time row it was opened on (its parent), a little in from
  // the gutter; flips above or clamps near the viewport's bottom edge.
  const ref = useRef<HTMLFormElement | null>(null);
  const getAnchor = useCallback(() => {
    const host = ref.current?.parentElement?.getBoundingClientRect();
    return host ? { top: host.top, left: host.left + POPOVER_INSET } : null;
  }, []);
  const { ref: panelRef, style: positionStyle } =
    useAnchoredPanel<HTMLFormElement>({
      getAnchor,
      width: POPOVER_WIDTH,
      zIndex: 40,
    });
  const setRefs = useCallback(
    (node: HTMLFormElement | null) => {
      ref.current = node;
      panelRef.current = node;
    },
    [panelRef],
  );

  useOutsidePress({ insideRefs: [ref], onDismiss: onClose });

  return (
    <form
      ref={setRefs}
      onSubmit={form.handleSubmit}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
      className="fixed overflow-y-auto rounded-lg border border-border-default bg-bg-card p-3 shadow-floating"
      style={positionStyle}
      aria-label={`Create slot at ${initialStartTime}`}
    >
      <div className="mb-2 flex items-center justify-between">
        <p className="text-body-sm font-medium text-text-primary">New slot</p>
        <IconButton label="Close manual slot form" onClick={onClose}>
          ×
        </IconButton>
      </div>

      <SlotFormFields
        form={form}
        blockTypeOptions={BLOCK_TYPES}
        blockTypeControl="buttons"
        showTaskPicker={tasks.length > 0}
        goals={goals}
        otherLinkedIds={otherLinkedIds}
        titlePlaceholder="Deep work, commute, dinner..."
      />

      <Button type="submit" variant="gold" size="sm" fullWidth>
        Create slot
      </Button>
    </form>
  );
}
