import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { MemoryListViewPayload } from "../../viewComponents/MemoryListView";
import {
  getViewComponent,
  getViewComponentForm,
} from "../../viewComponents/registry";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import "../../viewComponents";

const PAYLOAD: MemoryListViewPayload = {
  total: 3,
  enabled: true,
  groups: [
    {
      key: "people_home",
      label: "People & home",
      items: [
        {
          id: "m1",
          text: "Arjun is my brother. He lives in Pune and visits for Diwali.",
          category: "person",
          provenance: "Learned from your journal · 3 Oct",
          next: null,
        },
        {
          id: "m2",
          text: "Meenakshi is my landlord; rent is due on the 5th.",
          category: "home",
          provenance: "You told me · 2 Oct",
          next: null,
        },
      ],
    },
    {
      key: "rhythms",
      label: "Rhythms & schedules",
      items: [
        {
          id: "m3",
          text: "The maid comes Tuesdays and Fridays, around 10:00.",
          category: "schedule",
          provenance: "You told me · 12 Oct",
          next: "Tue 28 Oct, 10:00",
        },
      ],
    },
  ],
};

function renderList(
  payload: MemoryListViewPayload = PAYLOAD,
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  render(
    <ViewActionsProvider value={actions}>
      <ViewComponentHost componentId="memory.list" payload={payload} />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("memory.list View Component", () => {
  it("renders the server's grouped facts, provenance, and next-occurrence chip verbatim", () => {
    render(<ViewComponentHost componentId="memory.list" payload={PAYLOAD} />);

    expect(screen.getByTestId("memory-list-view")).toBeInTheDocument();
    expect(screen.getByText("People & home")).toBeInTheDocument();
    expect(screen.getByText("Rhythms & schedules")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Arjun is my brother. He lives in Pune and visits for Diwali.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Learned from your journal · 3 Oct"),
    ).toBeInTheDocument();
    expect(screen.getByText("You told me · 12 Oct")).toBeInTheDocument();
    expect(screen.getByText("Next: Tue 28 Oct, 10:00")).toBeInTheDocument();
  });

  it("ends on the quiet footer line", () => {
    render(<ViewComponentHost componentId="memory.list" payload={PAYLOAD} />);

    expect(
      screen.getByText(
        "Jarvis only knows what you tell it. Ask it to remember something →",
      ),
    ).toBeInTheDocument();
  });

  it("teaches the two example asks when there is nothing remembered yet", () => {
    render(
      <ViewComponentHost
        componentId="memory.list"
        payload={{ groups: [], total: 0, enabled: true }}
      />,
    );

    expect(screen.getByText(/Nothing yet/i)).toBeInTheDocument();
    expect(
      screen.getByText(/the maid comes Tuesdays and Fridays/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/I hate morning meetings/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Jarvis only knows what you tell it/i),
    ).toBeInTheDocument();
  });

  it("shows the paused line when the learning switch is off", () => {
    render(
      <ViewComponentHost
        componentId="memory.list"
        payload={{ ...PAYLOAD, enabled: false }}
      />,
    );

    expect(screen.getByText(/Memory is paused/i)).toBeInTheDocument();
  });

  it("declares its capability allowlist and renders in both forms", () => {
    const def = getViewComponent("memory.list");

    expect(getViewComponentForm("memory.list")).toBe("both");
    expect(def?.actions?.edit.capability).toBe("memory.update");
    expect(def?.actions?.forget.capability).toBe("memory.forget");
  });

  it("invokes the allowlisted edit with the memory id and new text", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("memory-action-edit-m1"));
    const input = screen.getByTestId("memory-edit-input-m1");
    expect(input).toHaveValue(
      "Arjun is my brother. He lives in Pune and visits for Diwali.",
    );
    fireEvent.change(input, {
      target: { value: "Arjun is my brother, in Pune." },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("memory.list", "edit", {
        memory_id: "m1",
        text: "Arjun is my brother, in Pune.",
      }),
    );
    await waitFor(() =>
      expect(
        screen.queryByTestId("memory-edit-input-m1"),
      ).not.toBeInTheDocument(),
    );
    // The Pane has no refetch: the row takes the new text locally.
    expect(
      screen.getByText("Arjun is my brother, in Pune."),
    ).toBeInTheDocument();
  });

  it("cancels an inline edit without invoking anything", () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("memory-action-edit-m1"));
    fireEvent.click(screen.getByTestId("memory-action-cancel-m1"));

    expect(
      screen.queryByTestId("memory-edit-input-m1"),
    ).not.toBeInTheDocument();
    expect(invokeAction).not.toHaveBeenCalled();
  });

  it("invokes the allowlisted forget with the memory id", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("memory-action-forget-m2"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("memory.list", "forget", {
        memory_id: "m2",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("memory-row-m2")).not.toBeInTheDocument(),
    );
  });

  it("falls back to the empty state when the last fact is forgotten", async () => {
    renderList({
      total: 1,
      enabled: true,
      groups: [
        {
          key: "preferences",
          label: "Preferences",
          items: [
            {
              id: "p1",
              text: "Filter coffee, no sugar.",
              category: "preference",
              provenance: "You told me · 9 Oct",
              next: null,
            },
          ],
        },
      ],
    });

    fireEvent.click(screen.getByTestId("memory-action-forget-p1"));

    await waitFor(() =>
      expect(screen.getByText(/Nothing yet/i)).toBeInTheDocument(),
    );
  });

  it("keeps the row read-only outside a View Actions host", () => {
    render(<ViewComponentHost componentId="memory.list" payload={PAYLOAD} />);

    expect(
      screen.queryByTestId("memory-action-edit-m1"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("memory-action-forget-m1"),
    ).not.toBeInTheDocument();
  });
});
