import { useState } from "react";
import { lifeAreaLabel } from "../lib/lifeArea";
import { cadenceLabel, defaultRecurrence } from "../lib/recurrence";
import type { GoalResponse } from "../types/goals";
import type { RecurrenceInput } from "../types/planner";
import { Input, Modal, Select } from "../ui";
import { GoalLinkPicker } from "./GoalLinkPicker";
import { RepeatEditor } from "./RepeatEditor";
import { TaskLinkPicker } from "./TaskLinkPicker";
import {
  LIFE_AREAS,
  type BlockTypeOption,
  type BlockTypeValue,
  type SlotForm,
} from "../hooks/useSlotForm";

interface SlotFormFieldsProps {
  form: SlotForm;
  blockTypeOptions: readonly BlockTypeOption[];
  blockTypeControl: "select" | "buttons";
  showTaskPicker: boolean;
  goals: GoalResponse[];
  otherLinkedIds?: Set<string>;
  titlePlaceholder?: string;
}

export function SlotFormFields({
  form,
  blockTypeOptions,
  blockTypeControl,
  showTaskPicker,
  goals,
  otherLinkedIds,
  titlePlaceholder,
}: SlotFormFieldsProps) {
  const hasLinkedTasks = form.selectedTaskIds.length > 0;
  const [repeatOpen, setRepeatOpen] = useState(false);
  const [repeatDraft, setRepeatDraft] = useState<RecurrenceInput>(
    () => form.recurrence ?? defaultRecurrence(form.slotDate),
  );

  const openRepeat = () => {
    setRepeatDraft(form.recurrence ?? defaultRecurrence(form.slotDate));
    setRepeatOpen(true);
  };

  // A running focus session has one editable thing: the work attached to it.
  // Its clock belongs to Finish, so no time/type/repeat/goal fields are shown;
  // the server keeps the session's title and life area as its own.
  if (form.isRunningSession) {
    return (
      <div className="mb-1">
        <p className="mb-2 text-tiny text-text-muted">
          Link the tasks you&apos;re working on. The timer keeps running.
        </p>
        {showTaskPicker && (
          <TaskLinkPicker
            tasks={form.pickerTasks}
            selectedIds={form.selectedTaskIds}
            onChange={form.setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        )}
        {form.error && (
          <p className="mt-2 text-tiny text-accent-red">{form.error}</p>
        )}
      </div>
    );
  }

  return (
    <>
      <label className="mb-2 block text-tiny font-medium text-text-muted">
        Slot title
        <Input
          className="mt-1"
          value={form.title}
          onChange={(event) => form.setTitle(event.target.value)}
          placeholder={titlePlaceholder}
        />
      </label>

      <div className="mb-2 grid grid-cols-2 gap-2">
        <label className="block text-tiny font-medium text-text-muted">
          Start time
          <Input
            className="mt-1"
            type="time"
            value={form.startTime}
            onChange={(event) => form.setStartTime(event.target.value)}
          />
        </label>
        <label className="block text-tiny font-medium text-text-muted">
          End time
          <Input
            className="mt-1"
            type="time"
            value={form.endTime}
            onChange={(event) => form.setEndTime(event.target.value)}
          />
        </label>
      </div>

      <div className="mb-2">
        <p className="mb-1 text-tiny font-medium text-text-muted">Life area</p>
        <div className="grid grid-cols-2 gap-1">
          {LIFE_AREAS.map((area) => (
            <button
              key={area}
              type="button"
              onClick={() => form.selectLifeArea(area)}
              className={`rounded border px-2 py-1 text-tiny transition-colors ${
                form.resolvedLifeArea === area
                  ? "border-accent-gold bg-accent-gold text-white"
                  : "border-border-default bg-bg-page text-text-primary hover:border-accent-gold-pale"
              }`}
              aria-pressed={form.resolvedLifeArea === area}
            >
              {lifeAreaLabel(area)}
            </button>
          ))}
        </div>
      </div>

      {blockTypeControl === "select" ? (
        <label className="mb-2 block text-tiny font-medium text-text-muted">
          Slot type
          <Select
            className="mt-1"
            value={form.blockType}
            onChange={(event) =>
              form.setBlockType(event.target.value as BlockTypeValue)
            }
          >
            {blockTypeOptions.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </Select>
        </label>
      ) : (
        <div className="mb-2">
          <p className="mb-1 text-tiny font-medium text-text-muted">Type</p>
          <div className="grid grid-cols-2 gap-1">
            {blockTypeOptions.map((type) => (
              <button
                key={type.value}
                type="button"
                onClick={() => form.setBlockType(type.value)}
                className={`rounded border px-2 py-1 text-tiny transition-colors ${
                  form.blockType === type.value
                    ? "border-accent-gold bg-accent-gold text-white"
                    : "border-border-default bg-bg-page text-text-primary hover:border-accent-gold-pale"
                }`}
                aria-pressed={form.blockType === type.value}
              >
                {type.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {form.hasMixedLinkedLifeAreas && (
        <p className="mb-2 rounded border border-accent-gold-pale bg-accent-gold/10 px-2 py-1 text-tiny text-accent-gold-dark">
          Linked tasks include both work and personal. This block is marked{" "}
          {lifeAreaLabel(form.resolvedLifeArea)}.
        </p>
      )}

      {(!hasLinkedTasks || form.recurrence) && (
        <div className="mb-3">
          <button
            type="button"
            aria-label="Repeat"
            onClick={openRepeat}
            className="flex w-full items-center justify-between rounded-md border border-border-default bg-bg-page px-3 py-2 text-left text-tiny text-text-primary transition-colors hover:border-accent-gold-pale"
          >
            <span className="text-micro uppercase tracking-label text-text-dim">
              Repeat
            </span>
            <span>
              {form.recurrence
                ? `↻ ${cadenceLabel(form.recurrence)}`
                : "Does not repeat"}
            </span>
          </button>
        </div>
      )}

      {(!hasLinkedTasks || form.recurrence) && (
        <Modal
          open={repeatOpen}
          onClose={() => setRepeatOpen(false)}
          title="Repeat"
          size="sm"
        >
          <RepeatEditor
            presentation="modal"
            value={repeatDraft}
            startDate={form.slotDate}
            onChange={setRepeatDraft}
            onSave={() => {
              form.setRecurrence(repeatDraft);
              setRepeatOpen(false);
            }}
            onRemove={() => {
              form.setRecurrence(null);
              setRepeatOpen(false);
            }}
            onCancel={() => setRepeatOpen(false)}
            allowQuota={false}
          />
        </Modal>
      )}

      {hasLinkedTasks && !form.recurrence && (
        <p className="mb-3 text-tiny italic text-text-dim">
          Unlink tasks to add a repeat; tasks can be attached to a single
          occurrence afterwards.
        </p>
      )}

      {showTaskPicker && form.canLinkTasks && (
        <div className="mb-3">
          <TaskLinkPicker
            tasks={form.pickerTasks}
            selectedIds={form.selectedTaskIds}
            onChange={form.setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        </div>
      )}

      {showTaskPicker && !form.canLinkTasks && (
        <p className="mb-3 text-tiny italic text-text-dim">
          Tasks can be attached to a single occurrence after you save this
          repeat.
        </p>
      )}

      <div className="mb-3">
        <GoalLinkPicker
          goals={goals}
          selectedGoalId={form.effectiveGoalId}
          onChange={form.setSelectedGoalId}
          readOnly={form.isGoalReadOnly}
        />
      </div>

      {form.error && (
        <p className="mb-2 text-tiny text-accent-red">{form.error}</p>
      )}
    </>
  );
}
