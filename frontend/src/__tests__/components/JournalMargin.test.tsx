import { fireEvent, render, screen } from "@testing-library/react";
import { createRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { JournalEditor } from "../../components/JournalEditor";
import { JournalMargin } from "../../components/JournalMargin";
import { placeNotes } from "../../lib/journalNotes";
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

const TEXT = "Paid the electric bill\nTired";

function setup(notes: JournalNote[], layout: "column" | "folded" = "column") {
  const onAct = vi.fn();
  const onDiscuss = vi.fn();
  render(
    <JournalMargin
      placed={placeNotes(TEXT, notes)}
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
      expect.objectContaining({
        n: 1,
        note: expect.objectContaining({ id: "n1" }),
      }),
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
    expect(screen.getByText("Needs your OK")).toBeInTheDocument();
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
          placed={placeNotes(TEXT, twins)}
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

  it("has Discuss on a note in every state", () => {
    const states = [
      "needs_ok",
      "done",
      "declined",
      "undone",
      "resolved",
    ] as const;
    setup(
      states.map((state, i) =>
        note({
          id: `n${i}`,
          state,
          label: `Note ${state}`,
          source_line: "Tired",
        }),
      ),
    );
    for (const state of states) {
      expect(
        screen.getByRole("button", { name: `Discuss: Note ${state}` }),
      ).toBeInTheDocument();
    }
  });

  it("packs the notes one under another, numbered 1..n in entry order", () => {
    setup([
      note({ id: "late", source_line: "Tired", label: "Second line" }),
      note({
        id: "early",
        source_line: "Paid the electric bill",
        label: "First line",
      }),
    ]);
    const notes = screen.getAllByTestId("journal-note");
    expect(notes.map((el) => el.getAttribute("data-note-id"))).toEqual([
      "early",
      "late",
    ]);
    expect(notes[0]).toHaveTextContent("1");
    expect(notes[1]).toHaveTextContent("2");
    // No absolute placement: they flow in one list.
    expect(notes[0].parentElement?.tagName).toBe("OL");
    expect(notes[0].style.top).toBe("");
  });

  it("lights the note a hovered or focused line marker belongs to, and the other way", () => {
    const notes = [
      note({ id: "n1", source_line: "Paid the electric bill" }),
      note({ id: "n2", source_line: "Tired", label: "Logged tiredness" }),
    ];
    function Pair() {
      const [active, setActive] = useState<string | null>(null);
      const placed = placeNotes(TEXT, notes);
      return (
        <>
          <JournalEditor
            text={TEXT}
            onChange={vi.fn()}
            textareaRef={createRef<HTMLTextAreaElement>()}
            placed={placed}
            activeNoteId={active}
            onActive={setActive}
          />
          <JournalMargin
            placed={placed}
            layout="column"
            activeNoteId={active}
            onActive={setActive}
            onAct={vi.fn()}
            onDiscuss={vi.fn()}
          />
        </>
      );
    }
    render(<Pair />);
    const lineOf = (n: number) =>
      screen.getByTestId("journal-mirror").children[n];

    // Marker -> note and line.
    fireEvent.focus(screen.getByTestId("journal-marker-2"));
    const second = screen
      .getAllByTestId("journal-note")
      .find((el) => el.getAttribute("data-note-id") === "n2");
    expect(second).toHaveAttribute("data-active", "true");
    expect(lineOf(1)).toHaveAttribute("data-highlight", "true");
    fireEvent.blur(screen.getByTestId("journal-marker-2"));
    expect(second).not.toHaveAttribute("data-active");

    // Note (by keyboard focus on its button) -> line.
    fireEvent.focus(
      screen.getByRole("button", {
        name: "Discuss: Marked 'Pay electric bill' done",
      }),
    );
    expect(lineOf(0)).toHaveAttribute("data-highlight", "true");
    expect(lineOf(1)).not.toHaveAttribute("data-highlight");

    // Hover works too.
    fireEvent.mouseEnter(screen.getByTestId("journal-marker-2"));
    expect(lineOf(1)).toHaveAttribute("data-highlight", "true");
  });
});
