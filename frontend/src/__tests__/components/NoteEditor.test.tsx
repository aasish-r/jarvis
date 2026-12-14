import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { NoteEditor } from "../../components/NoteEditor";
import type { NoteList } from "../../types/notes";

const LISTS: NoteList[] = [
  {
    id: "l1",
    name: "Recipes",
    description: "",
    note_count: 0,
    linked_tasks: [],
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
  },
];

describe("NoteEditor labels", () => {
  it("links every field to its label on a new note", () => {
    render(
      <NoteEditor
        note={null}
        lists={LISTS}
        tagVocabulary={[]}
        defaultListId="l1"
        onSave={vi.fn()}
        onCancel={vi.fn()}
        pending={false}
      />,
    );
    expect(screen.getByLabelText("Title").tagName).toBe("INPUT");
    expect(screen.getByLabelText("Body").tagName).toBe("TEXTAREA");
    expect(screen.getByLabelText("Link (optional)").tagName).toBe("INPUT");
    expect(screen.getByLabelText("List").tagName).toBe("SELECT");
    expect(screen.getByLabelText("Tags").tagName).toBe("INPUT");
  });
});
