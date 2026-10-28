import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SlotFormFields } from "../../components/SlotFormFields";
import { CREATE_BLOCK_TYPES, useSlotForm } from "../../hooks/useSlotForm";
import type { RecurrenceInput } from "../../types/planner";

const daily: RecurrenceInput = {
  freq: "daily",
  interval: 1,
  weekdays: [],
  month_day: null,
  until: null,
  count: null,
};

function CreateFields() {
  const form = useSlotForm({
    mode: "create",
    tasks: [],
    selectedDate: "2026-09-21",
    initialStartTime: "09:00",
    initialEndTime: "10:00",
    onCreate: vi.fn(),
    onClose: vi.fn(),
  });
  return (
    <>
      <button type="button" onClick={() => form.setRecurrence(daily)}>
        Set repeat
      </button>
      <SlotFormFields
        form={form}
        blockTypeOptions={CREATE_BLOCK_TYPES}
        blockTypeControl="select"
        showTaskPicker
        goals={[]}
      />
    </>
  );
}

describe("SlotFormFields on a new slot", () => {
  it("keeps the task picker for a one-off slot", () => {
    render(<CreateFields />);

    expect(screen.getByLabelText("Search tasks")).toBeInTheDocument();
  });

  it("hides the picker for a new repeat and points at a single occurrence", () => {
    render(<CreateFields />);

    fireEvent.click(screen.getByRole("button", { name: "Set repeat" }));

    expect(screen.queryByLabelText("Search tasks")).not.toBeInTheDocument();
    expect(screen.getByText(/single occurrence/i)).toBeInTheDocument();
    expect(
      screen.queryByText(/can't be linked to a repeating slot yet/i),
    ).not.toBeInTheDocument();
  });

  it("never offers the quota cadence on a planner slot", () => {
    render(<CreateFields />);

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));

    expect(screen.getByRole("button", { name: "Weekly" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "N times a week/month" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Quota target")).not.toBeInTheDocument();
  });
});
