import { lifeAreaLabel } from "../lib/lifeArea";
import type { GoalResponse } from "../types/goals";
import { Input, Select } from "../ui";
import { GoalLinkPicker } from "./GoalLinkPicker";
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

      {showTaskPicker && (
        <div className="mb-3">
          <TaskLinkPicker
            tasks={form.pickerTasks}
            selectedIds={form.selectedTaskIds}
            onChange={form.setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        </div>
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
