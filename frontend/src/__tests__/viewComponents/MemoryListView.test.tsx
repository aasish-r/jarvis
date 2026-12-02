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
      key: "everywhere",
      label: "Everywhere",
      used_when: "Used in every conversation",
      items: [
        {
          id: "m1",
          text: "I hate morning meetings.",
          category: "preference",
          kind: "preference",
          provenance: "Learned from your journal · 3 Oct",
          quote: "I hate morning meetings",
          next: null,
        },
      ],
    },
    {
      key: "planning",
      label: "Planning",
      used_when: "Used when Jarvis plans or schedules",
      items: [
        {
          id: "m2",
          text: "No meetings before 10.",
          category: "schedule",
          kind: "rule",
          provenance: "You told me · 2 Oct",
          next: null,
        },
        {
          id: "m3",
          text: "The maid comes Tuesdays and Fridays, around 10:00.",
          category: "schedule",
          kind: "fact",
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
  it("groups by domain under used-when headings, with kind labels and quotes", () => {
    render(<ViewComponentHost componentId="memory.list" payload={PAYLOAD} />);

    expect(screen.getByText("Everywhere")).toBeInTheDocument();
    expect(screen.getByText("1 of 8")).toBeInTheDocument();
    expect(screen.getByText("Used in every conversation")).toBeInTheDocument();
    expect(screen.getByText("Planning")).toBeInTheDocument();
    expect(
      screen.getByText("Used when Jarvis plans or schedules"),
    ).toBeInTheDocument();
    // Empty groups stay hidden.
    expect(screen.queryByText("Money")).not.toBeInTheDocument();
    expect(screen.queryByText("Looked up")).not.toBeInTheDocument();
    expect(screen.getByText("rule")).toBeInTheDocument();
    expect(screen.getByText("preference")).toBeInTheDocument();
    expect(screen.getByText("“I hate morning meetings”")).toBeInTheDocument();
    expect(
      screen.getByText("Learned from your journal · 3 Oct"),
    ).toBeInTheDocument();
    expect(screen.getByText("Next: Tue 28 Oct, 10:00")).toBeInTheDocument();
    // Each group is a named region (the journey script finds groups this way).
    expect(
      screen.getByRole("region", { name: "Planning" }),
    ).toBeInTheDocument();
  });

  it("shows a Pane saved before #552 under Looked up instead of empty", () => {
    const old: MemoryListViewPayload = {
      total: 1,
      enabled: true,
      groups: [
        {
          key: "people_home",
          label: "People & home",
          items: [
            {
              id: "m9",
              text: "Amma's birthday is 14 Nov",
              category: "person",
              kind: "fact",
              provenance: "You told me · 1 Sep",
              next: null,
            },
          ],
        },
      ],
    };
    render(<ViewComponentHost componentId="memory.list" payload={old} />);

    expect(screen.getByText("Amma's birthday is 14 Nov")).toBeInTheDocument();
    expect(screen.getByText("Looked up")).toBeInTheDocument();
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
    expect(input).toHaveValue("I hate morning meetings.");
    fireEvent.change(input, {
      target: { value: "I dislike morning meetings." },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("memory.list", "edit", {
        memory_id: "m1",
        text: "I dislike morning meetings.",
      }),
    );
    await waitFor(() =>
      expect(
        screen.queryByTestId("memory-edit-input-m1"),
      ).not.toBeInTheDocument(),
    );
    // The Pane has no refetch: the row takes the new text locally.
    expect(screen.getByText("I dislike morning meetings.")).toBeInTheDocument();
  });

  it("moves a row to the picked group on save, without a separate Move control", async () => {
    const invokeAction = renderList();

    fireEvent.click(screen.getByTestId("memory-action-edit-m2"));
    fireEvent.change(screen.getByTestId("memory-edit-domain-m2"), {
      target: { value: "everywhere" },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m2"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("memory.list", "edit", {
        memory_id: "m2",
        text: "No meetings before 10.",
        domain: "everywhere",
      }),
    );
    await waitFor(() => expect(screen.getByText("2 of 8")).toBeInTheDocument());
    expect(screen.queryByText(/^Move/)).not.toBeInTheDocument();
  });

  it("keeps the edit open and shows the refusal when Everywhere is full", async () => {
    const message =
      "Everywhere already holds 8 memories; move one to another group first.";
    renderList(
      PAYLOAD,
      vi.fn(async () => {
        throw new Error(message);
      }),
    );

    fireEvent.click(screen.getByTestId("memory-action-edit-m2"));
    fireEvent.change(screen.getByTestId("memory-edit-domain-m2"), {
      target: { value: "everywhere" },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m2"));

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByTestId("memory-edit-input-m2")).toBeInTheDocument();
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
          key: "everywhere",
          label: "Everywhere",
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

describe("MemoryListView focus_memory_id", () => {
  it("marks the focused memory and leaves the others unmarked", () => {
    render(
      <ViewComponentHost
        componentId="memory.list"
        payload={{
          groups: [
            {
              key: "planning",
              label: "Planning",
              items: [
                {
                  id: "a",
                  text: "First",
                  category: "other",
                  provenance: "You told me",
                  next: null,
                },
                {
                  id: "b",
                  text: "Second",
                  category: "other",
                  provenance: "You told me",
                  next: null,
                },
              ],
            },
          ],
          total: 2,
          enabled: true,
          focus_memory_id: "b",
        }}
      />,
    );
    expect(screen.getByTestId("memory-row-b")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getByTestId("memory-row-a")).not.toHaveAttribute(
      "aria-current",
    );
  });
});
