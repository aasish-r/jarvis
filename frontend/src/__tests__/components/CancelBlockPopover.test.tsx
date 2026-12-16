import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CancelBlockPopover } from "../../components/CancelBlockPopover";
import type { RecurrenceInput, TimeBlockOut } from "../../types/planner";

const { cancelSlotMock } = vi.hoisted(() => ({
  cancelSlotMock: vi.fn(async () => ({})),
}));

vi.mock("../../api/planner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/planner")>();
  return { ...actual, cancelSlot: cancelSlotMock };
});

const weekly: RecurrenceInput = {
  freq: "weekly",
  interval: 1,
  weekdays: [0, 2, 4],
  month_day: null,
  until: null,
  count: null,
};

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "block-1",
    title: "Draft the coaching summary",
    starts_at: "2026-10-22T10:00:00",
    ends_at: "2026-10-22T11:00:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "work",
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

function renderPopover(
  block: TimeBlockOut = makeBlock(),
  props: Partial<React.ComponentProps<typeof CancelBlockPopover>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  const onDismiss = vi.fn();
  const onCommitted = vi.fn();
  render(
    <QueryClientProvider client={queryClient}>
      <CancelBlockPopover
        block={block}
        x={20}
        y={20}
        onDismiss={onDismiss}
        onCommitted={onCommitted}
        {...props}
      />
    </QueryClientProvider>,
  );
  return { onDismiss, onCommitted };
}

beforeEach(() => {
  cancelSlotMock.mockReset();
  cancelSlotMock.mockResolvedValue({});
});

describe("CancelBlockPopover", () => {
  it("cancels with no reason through the planner route", async () => {
    const { onCommitted } = renderPopover();

    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();
    // None of the eight is selected and submitting is still allowed.
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(cancelSlotMock).toHaveBeenCalledWith("block-1", {
        reason: undefined,
        scope: "this",
      }),
    );
    await waitFor(() => expect(onCommitted).toHaveBeenCalled());
  });

  it("sends a chosen reason and has no note field", async () => {
    renderPopover();

    expect(screen.queryByLabelText("Note")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("cancel-reason-capacity"));
    expect(screen.getByTestId("cancel-reason-capacity")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(cancelSlotMock).toHaveBeenCalledWith("block-1", {
        reason: "capacity",
        scope: "this",
      }),
    );
  });

  it("toggles a reason off again", () => {
    renderPopover();

    fireEvent.click(screen.getByTestId("cancel-reason-avoidance"));
    expect(screen.getByTestId("cancel-reason-avoidance")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByTestId("cancel-reason-avoidance"));
    expect(screen.getByTestId("cancel-reason-avoidance")).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("asks for a scope only on a recurring block", () => {
    renderPopover();

    expect(screen.queryByTestId("cancel-scope-this")).not.toBeInTheDocument();
  });

  it("defaults a recurring block's scope to this slot and sends a chosen scope", async () => {
    renderPopover(makeBlock({ series_id: "series-1", recurrence: weekly }));

    expect(screen.getByTestId("cancel-scope-this")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByTestId("cancel-scope-all"));
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(cancelSlotMock).toHaveBeenCalledWith(
        "block-1",
        expect.objectContaining({ scope: "all" }),
      ),
    );
  });

  it("writes nothing on a click-away", () => {
    const { onDismiss, onCommitted } = renderPopover();

    fireEvent.pointerDown(document.body);

    expect(cancelSlotMock).not.toHaveBeenCalled();
    expect(onDismiss).toHaveBeenCalled();
    expect(onCommitted).not.toHaveBeenCalled();
  });

  it("writes nothing on Escape", () => {
    const { onDismiss } = renderPopover();

    fireEvent.keyDown(document, { key: "Escape" });

    expect(cancelSlotMock).not.toHaveBeenCalled();
    expect(onDismiss).toHaveBeenCalled();
  });

  it("stays open and shows the server detail when the write fails", async () => {
    cancelSlotMock.mockRejectedValue({
      response: { data: { detail: "That slot is already cancelled." } },
    });
    const { onCommitted } = renderPopover();

    fireEvent.click(screen.getByTestId("cancel-submit"));

    expect(
      await screen.findByText("That slot is already cancelled."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();
    expect(onCommitted).not.toHaveBeenCalled();
  });
});
