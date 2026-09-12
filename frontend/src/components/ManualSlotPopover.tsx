import { useCallback } from "react";
import type { GoalResponse } from "../types/goals";
import type { SlotCreateRequest, TaskSummaryOut } from "../types/planner";
import { Button, IconButton } from "../ui";
import { SlotFormFields } from "./SlotFormFields";
import {
  CREATE_BLOCK_TYPES,
  computePopoverPosition,
  useSlotForm,
  useViewportClamp,
} from "../hooks/useSlotForm";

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

  const computePosition = useCallback(
    (contentRect: DOMRect, hostRect: DOMRect | null) =>
      computePopoverPosition(contentRect, hostRect, window.innerHeight),
    [],
  );
  const { ref, style: positionStyle } = useViewportClamp<HTMLFormElement>(
    { top: 0, left: 60, width: 280 },
    computePosition,
  );

  return (
    <form
      ref={ref}
      onSubmit={form.handleSubmit}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
      className="absolute z-40 rounded-lg border border-border-default bg-bg-card p-3 shadow-floating"
      style={positionStyle}
      aria-label={`Create slot at ${initialStartTime}`}
    >
      <div className="mb-2 flex items-center justify-between">
        <p className="text-label font-medium text-text-primary">New slot</p>
        <IconButton label="Close manual slot form" onClick={onClose}>
          ×
        </IconButton>
      </div>

      <SlotFormFields
        form={form}
        blockTypeOptions={CREATE_BLOCK_TYPES}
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
