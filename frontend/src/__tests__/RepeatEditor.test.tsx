import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { RepeatEditor } from "../components/RepeatEditor";
import {
  changeToQuota,
  withQuotaPeriod,
  withQuotaTarget,
} from "../lib/recurrence";
import type { RecurrenceInput } from "../types/recurrence";

function weeklyRule(): RecurrenceInput {
  return {
    freq: "weekly",
    interval: 1,
    weekdays: [0],
    month_day: null,
    until: null,
    count: null,
  };
}

function Harness({
  initial = weeklyRule(),
  allowQuota = true,
  onChange,
}: {
  initial?: RecurrenceInput;
  allowQuota?: boolean;
  onChange?: (rule: RecurrenceInput) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <RepeatEditor
      value={value}
      startDate="2026-10-26"
      onChange={(rule) => {
        setValue(rule);
        onChange?.(rule);
      }}
      onSave={vi.fn()}
      onRemove={vi.fn()}
      onCancel={vi.fn()}
      allowQuota={allowQuota}
    />
  );
}

describe("RepeatEditor quota choice", () => {
  it("offers N times a week as the fourth choice and switches to a quota", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(
      screen.getByRole("button", { name: "N times a week/month" }),
    );

    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({
        cadence: "quota",
        period: "week",
        target_count: 3,
        weekdays: [],
        month_day: null,
      }),
    );
    // The fixed-day picker gives way to the target stepper and the quiet line.
    expect(
      screen.queryByRole("button", { name: "Day 0" }),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "3 times a week",
    );
    expect(
      screen.getByText(
        "any day counts — nothing is planned for a specific day",
      ),
    ).toBeInTheDocument();
  });

  it("steps the target between 1 and 7", () => {
    render(<Harness initial={changeToQuota(weeklyRule())} />);

    fireEvent.click(screen.getByRole("button", { name: "Increase target" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "4 times a week",
    );

    fireEvent.click(screen.getByRole("button", { name: "Decrease target" }));
    fireEvent.click(screen.getByRole("button", { name: "Decrease target" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "2 times a week",
    );
    expect(
      screen.getByRole("button", { name: "Decrease target" }),
    ).not.toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Decrease target" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "1 time a week",
    );
    expect(
      screen.getByRole("button", { name: "Decrease target" }),
    ).toBeDisabled();
  });

  it("does not let the target rise above seven", () => {
    render(
      <Harness initial={changeToQuota({ ...weeklyRule(), target_count: 7 })} />,
    );

    expect(
      screen.getByRole("button", { name: "Increase target" }),
    ).toBeDisabled();
  });

  it("returns to the fixed days when a frequency is chosen again", () => {
    const onChange = vi.fn();
    render(
      <Harness initial={changeToQuota(weeklyRule())} onChange={onChange} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Weekly" }));

    expect(onChange.mock.calls.at(-1)?.[0]).not.toHaveProperty("cadence");
    expect(screen.getByRole("button", { name: "Day 0" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Quota target")).not.toBeInTheDocument();
  });
});

describe("RepeatEditor monthly quota", () => {
  it("switches the period and lets the target rise to 31", () => {
    const onChange = vi.fn();
    render(
      <Harness initial={changeToQuota(weeklyRule())} onChange={onChange} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Month" }));
    expect(onChange.mock.calls.at(-1)?.[0]).toMatchObject({
      cadence: "quota",
      period: "month",
      target_count: 3,
    });

    fireEvent.click(screen.getByRole("button", { name: "Increase target" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "4 times a month",
    );

    const twelve = withQuotaTarget(onChange.mock.calls.at(-1)?.[0], 12);
    expect(twelve.target_count).toBe(12);
  });

  it("clamps a monthly target back to seven when the week returns", () => {
    const monthly = withQuotaTarget(
      withQuotaPeriod(changeToQuota(weeklyRule()), "month"),
      12,
    );
    render(<Harness initial={monthly} />);

    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "12 times a month",
    );
    fireEvent.click(screen.getByRole("button", { name: "Week" }));

    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "7 times a week",
    );
    expect(
      screen.getByRole("button", { name: "Increase target" }),
    ).toBeDisabled();
  });
});

describe("RepeatEditor without quota", () => {
  it("keeps the planner slot editor to the three fixed frequencies", () => {
    render(<Harness allowQuota={false} />);

    expect(screen.getByRole("button", { name: "Daily" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Weekly" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Monthly" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "N times a week/month" }),
    ).not.toBeInTheDocument();
  });
});
