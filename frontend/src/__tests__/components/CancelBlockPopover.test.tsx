import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CancelBlockPopover } from "../../components/CancelBlockPopover";
import type { RecurrenceInput, TimeBlockOut } from "../../types/planner";

const { createDispositionMock } = vi.hoisted(() => ({
  createDispositionMock: vi.fn(),
}));

vi.mock("../../api/coaching", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/coaching")>();
  return { ...actual, createDisposition: createDispositionMock };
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
  createDispositionMock.mockReset();
  createDispositionMock.mockResolvedValue({
    item: {
      ref_type: "time_block",
      ref_id: "block-1",
      title: "Draft the coaching summary",
      status: "cancelled",
      minutes: 60,
      disposition: null,
    },
    next_step: "",
    day_line: null,
  });
});

describe("CancelBlockPopover", () => {
  it("drops with no reason, note, scope and the block's own day", async () => {
    const { onCommitted } = renderPopover();

    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();
    // None of the eight is selected and submitting is still allowed.
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith({
        ref_type: "time_block",
        ref_id: "block-1",
        outcome: "dropped",
        reason: undefined,
        note: undefined,
        scope: "this",
        day: "2026-10-22",
      }),
    );
    await waitFor(() => expect(onCommitted).toHaveBeenCalled());
  });

  it("sends a chosen reason and a trimmed note", async () => {
    renderPopover();

    fireEvent.click(screen.getByTestId("cancel-reason-capacity"));
    expect(screen.getByTestId("cancel-reason-capacity")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "  travel week  " },
    });
    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({
          reason: "capacity",
          note: "travel week",
        }),
      ),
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
    const { unmount } = render(
      <QueryClientProvider client={new QueryClient()}>
        <CancelBlockPopover
          block={makeBlock()}
          x={20}
          y={20}
          onDismiss={vi.fn()}
          onCommitted={vi.fn()}
        />
      </QueryClientProvider>,
    );

    expect(screen.queryByTestId("cancel-scope-this")).not.toBeInTheDocument();
    unmount();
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
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({ scope: "all" }),
      ),
    );
  });

  it("writes nothing on a click-away", () => {
    const { onDismiss, onCommitted } = renderPopover();

    fireEvent.mouseDown(document.body);

    expect(createDispositionMock).not.toHaveBeenCalled();
    expect(onDismiss).toHaveBeenCalled();
    expect(onCommitted).not.toHaveBeenCalled();
  });

  it("writes nothing on Escape", () => {
    const { onDismiss } = renderPopover();

    fireEvent.keyDown(document, { key: "Escape" });

    expect(createDispositionMock).not.toHaveBeenCalled();
    expect(onDismiss).toHaveBeenCalled();
  });

  it("stays open and shows the server detail when the write fails", async () => {
    createDispositionMock.mockRejectedValue({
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
