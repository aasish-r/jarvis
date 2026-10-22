import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ResolutionSheet } from "../../components/ResolutionSheet";
import type { ResolutionTarget } from "../../lib/resolution";

const { createDispositionMock } = vi.hoisted(() => ({
  createDispositionMock: vi.fn(),
}));

vi.mock("../../api/coaching", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/coaching")>();
  return { ...actual, createDisposition: createDispositionMock };
});

function makeTarget(
  overrides: Partial<ResolutionTarget> = {},
): ResolutionTarget {
  return {
    refType: "time_block",
    refId: "block-1",
    title: "Draft the coaching summary",
    status: "missed",
    startsAt: "2026-10-22T10:00:00",
    endsAt: "2026-10-22T11:00:00",
    recurring: false,
    focusBlock: false,
    day: "2026-10-22",
    ...overrides,
  };
}

function renderSheet(
  target: ResolutionTarget,
  props: Partial<React.ComponentProps<typeof ResolutionSheet>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const onClose = vi.fn();
  const onResolved = vi.fn();
  const onDoneFocus = vi.fn();
  render(
    <QueryClientProvider client={queryClient}>
      <ResolutionSheet
        target={target}
        onClose={onClose}
        onResolved={onResolved}
        onDoneFocus={onDoneFocus}
        {...props}
      />
    </QueryClientProvider>,
  );
  return { onClose, onResolved, onDoneFocus };
}

function choose(label: "Done" | "Move" | "Dropped") {
  fireEvent.click(screen.getByRole("radio", { name: new RegExp(label) }));
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
}

beforeEach(() => {
  createDispositionMock.mockReset();
  createDispositionMock.mockResolvedValue({
    item: {
      ref_type: "time_block",
      ref_id: "block-1",
      title: "Draft the coaching summary",
      status: "done",
      minutes: 60,
      disposition: null,
    },
    next_step: "",
    day_line: null,
  });
});

describe("ResolutionSheet", () => {
  it("offers exactly Done, Move and Dropped, and never a Moved action", () => {
    renderSheet(makeTarget());

    expect(screen.getByRole("radio", { name: /^Done/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /^Move/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /^Dropped/ })).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /^Moved/ })).toBeNull();
    expect(screen.getByText("60 min · task block")).toBeInTheDocument();
    expect(screen.getByText("10:00 – 11:00")).toBeInTheDocument();
  });

  it("writes done for the day the item belongs to and closes", async () => {
    const { onClose, onResolved } = renderSheet(makeTarget());

    choose("Done");

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith({
        ref_type: "time_block",
        ref_id: "block-1",
        outcome: "done",
        day: "2026-10-22",
      }),
    );
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(onResolved).toHaveBeenCalled();
  });

  it("continues into the existing focus check-in after done on a focus block", async () => {
    const { onClose, onDoneFocus } = renderSheet(
      makeTarget({ focusBlock: true, title: "Deep work" }),
    );

    choose("Done");

    await waitFor(() => expect(onDoneFocus).toHaveBeenCalled());
    expect(onDoneFocus.mock.calls[0][0]).toMatchObject({
      refId: "block-1",
      focusBlock: true,
    });
    expect(onClose).toHaveBeenCalled();
  });

  it("cannot submit a move without a destination", () => {
    renderSheet(makeTarget());

    choose("Move");

    expect(
      screen.getByRole("heading", { name: "Where to move it?" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Move it" })).toBeDisabled();
    expect(createDispositionMock).not.toHaveBeenCalled();
  });

  it("moves to tomorrow at the same local time with the same duration", async () => {
    const { onClose } = renderSheet(makeTarget());

    choose("Move");
    fireEvent.click(
      screen.getByRole("radio", { name: /Tomorrow at the same time/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Move it" }));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith({
        ref_type: "time_block",
        ref_id: "block-1",
        outcome: "moved",
        destination: {
          starts_at: "2026-10-23T10:00:00",
          ends_at: "2026-10-23T11:00:00",
          scope: "this",
        },
        day: "2026-10-22",
        reason: undefined,
        note: undefined,
      }),
    );
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("moves to a picked date and time", async () => {
    renderSheet(makeTarget());

    choose("Move");
    fireEvent.click(
      screen.getByRole("radio", { name: /Pick a date and time/ }),
    );
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2026-10-26" },
    });
    fireEvent.change(screen.getByLabelText("Time"), {
      target: { value: "14:30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Move it" }));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({
          outcome: "moved",
          destination: {
            starts_at: "2026-10-26T14:30:00",
            ends_at: "2026-10-26T15:30:00",
            scope: "this",
          },
        }),
      ),
    );
  });

  it("sends the chosen recurrence scope for a recurring block", async () => {
    renderSheet(makeTarget({ recurring: true }));

    choose("Move");
    expect(
      screen.getByRole("button", { name: "This slot" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "This and following" }));
    fireEvent.click(
      screen.getByRole("radio", { name: /Tomorrow at the same time/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Move it" }));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({
          destination: expect.objectContaining({ scope: "following" }),
        }),
      ),
    );
  });

  it("offers backlog for a task and sends it without a date", async () => {
    renderSheet(
      makeTarget({
        refType: "task",
        refId: "task-1",
        status: "scheduled",
        startsAt: null,
        endsAt: null,
        scheduledDate: "2026-10-22",
        scheduledTime: "09:00",
      }),
    );

    choose("Move");
    fireEvent.click(screen.getByRole("radio", { name: /Backlog/ }));
    fireEvent.click(screen.getByRole("button", { name: "Move it" }));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({
          ref_type: "task",
          ref_id: "task-1",
          outcome: "moved",
          destination: { backlog: true },
        }),
      ),
    );
  });

  it("drops without a reason only after one of the eight is picked", async () => {
    renderSheet(makeTarget());

    choose("Dropped");

    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /Things changed/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({
          outcome: "dropped",
          reason: "context-changed",
          day: "2026-10-22",
        }),
      ),
    );
  });

  it("writes nothing when dismissed", () => {
    const { onClose } = renderSheet(makeTarget());

    fireEvent.click(screen.getByRole("button", { name: "Dismiss for now" }));

    expect(onClose).toHaveBeenCalled();
    expect(createDispositionMock).not.toHaveBeenCalled();
  });

  it("surfaces the server detail and stays open when the write fails", async () => {
    createDispositionMock.mockRejectedValue({
      response: {
        data: { detail: "A moved block must end after it starts." },
      },
    });
    const { onClose } = renderSheet(makeTarget());

    choose("Done");

    expect(
      await screen.findByText("A moved block must end after it starts."),
    ).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(
      screen.getByRole("dialog", { name: "Draft the coaching summary" }),
    ).toBeInTheDocument();
  });

  it("keeps a provided move reason optional and sends it when chosen", async () => {
    renderSheet(makeTarget());

    choose("Move");
    fireEvent.click(
      screen.getByRole("button", { name: "Life got in the way" }),
    );
    fireEvent.click(
      screen.getByRole("radio", { name: /Tomorrow at the same time/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Move it" }));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith(
        expect.objectContaining({ reason: "capacity" }),
      ),
    );
  });
});
