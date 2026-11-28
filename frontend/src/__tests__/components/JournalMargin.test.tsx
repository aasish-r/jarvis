import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { JournalMargin } from "../../components/JournalMargin";
import type { JournalNote } from "../../types/journal";

function note(over: Partial<JournalNote>): JournalNote {
  return {
    id: "n1",
    date: "2026-11-28",
    source_line: "Paid the electric bill",
    state: "done",
    label: "Marked 'Pay electric bill' done",
    ref_type: "task",
    ref_id: "t1",
    assistant_action_id: "a1",
    pending_action_id: null,
    choices: [],
    chosen_choice_id: null,
    created_at: "",
    updated_at: "",
    ...over,
  };
}

function setup(notes: JournalNote[], layout: "column" | "folded" = "column") {
  const onAct = vi.fn();
  const onDiscuss = vi.fn();
  render(
    <JournalMargin
      notes={notes}
      text={"Paid the electric bill\nTired"}
      layout={layout}
      onAct={onAct}
      onDiscuss={onDiscuss}
    />,
  );
  return { onAct, onDiscuss };
}

describe("JournalMargin", () => {
  it("offers Undo and Discuss on a done note", () => {
    const { onAct, onDiscuss } = setup([note({})]);
    fireEvent.click(screen.getByRole("button", { name: /Undo:/ }));
    expect(onAct).toHaveBeenCalledWith({ kind: "undo", actionId: "a1" });
    fireEvent.click(screen.getByRole("button", { name: /Discuss:/ }));
    expect(onDiscuss).toHaveBeenCalledWith(
      expect.objectContaining({ id: "n1" }),
    );
  });

  it("shows an undone note as undone, with no Undo", () => {
    setup([note({ state: "undone" })]);
    expect(screen.getByText("Undone")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Undo:/ })).toBeNull();
  });

  it("shows one-tap choices on an unclear note", () => {
    const { onAct } = setup([
      note({
        state: "needs_ok",
        assistant_action_id: null,
        choices: [
          { id: "c1", label: "Pay electric bill", capability: "x", params: {} },
          { id: "c2", label: "Leave it", capability: null, params: {} },
        ],
      }),
    ]);
    expect(screen.getByText("needs your OK")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pay electric bill" }));
    expect(onAct).toHaveBeenCalledWith({
      kind: "choose",
      noteId: "n1",
      choiceId: "c1",
    });
  });

  it("shows Approve/Reject for a staged destructive action", () => {
    const { onAct } = setup([
      note({
        state: "needs_ok",
        assistant_action_id: null,
        pending_action_id: "p9",
      }),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onAct).toHaveBeenNthCalledWith(1, {
      kind: "approve",
      pendingId: "p9",
    });
    expect(onAct).toHaveBeenNthCalledWith(2, {
      kind: "reject",
      pendingId: "p9",
    });
  });

  it("folds into one line that opens the same notes", () => {
    setup([note({}), note({ id: "n2", label: "Logged a walk" })], "folded");
    expect(screen.queryByTestId("journal-note")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "2 things from this entry" }),
    );
    expect(screen.getAllByTestId("journal-note")).toHaveLength(2);
  });

  it("names each note by its id, even when two share a label", () => {
    const twins = [
      note({ id: "n1", label: "Logged a 5k run", state: "undone" }),
      note({ id: "n2", label: "Logged a 5k run" }),
    ];
    for (const layout of ["column", "folded"] as const) {
      const { unmount } = render(
        <JournalMargin
          notes={twins}
          text={"Paid the electric bill\nTired"}
          layout={layout}
          onAct={vi.fn()}
          onDiscuss={vi.fn()}
        />,
      );
      if (layout === "folded") {
        fireEvent.click(
          screen.getByRole("button", { name: "2 things from this entry" }),
        );
      }
      const notes = screen.getAllByTestId("journal-note");
      expect(
        notes.map((el) => [
          el.getAttribute("data-note-id"),
          el.getAttribute("data-state"),
        ]),
      ).toEqual([
        ["n1", "undone"],
        ["n2", "done"],
      ]);
      unmount();
    }
  });

  it("grows to cover notes placed beyond the editor, so nothing below is overlapped", () => {
    const spy = vi
      .spyOn(HTMLElement.prototype, "offsetHeight", "get")
      .mockImplementation(function (this: HTMLElement) {
        return this.querySelector("[data-testid='journal-note']") ? 60 : 0;
      });
    try {
      render(
        <JournalMargin
          notes={[
            note({ id: "n1", source_line: "Paid the electric bill" }),
            note({ id: "n2", source_line: "Tired" }),
          ]}
          text={"Paid the electric bill\nTired"}
          lineTops={[900, 920]}
          layout="column"
          onAct={vi.fn()}
          onDiscuss={vi.fn()}
        />,
      );
      // n1 at 900, n2 pushed to 968; its bottom is 1028.
      const margin = screen.getByTestId("journal-margin");
      expect(parseInt(margin.style.minHeight, 10)).toBeGreaterThanOrEqual(1028);
    } finally {
      spy.mockRestore();
    }
  });
});
