import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Note, NoteList } from "../types/notes";

vi.mock("../api/notes", () => ({
  listNoteLists: vi.fn(),
  listNotes: vi.fn(),
  getTags: vi.fn(),
  createNote: vi.fn(),
  updateNote: vi.fn(),
  deleteNote: vi.fn(),
  createNoteList: vi.fn(),
  updateNoteList: vi.fn(),
  deleteNoteList: vi.fn(),
  linkNoteListTask: vi.fn(),
  unlinkNoteListTask: vi.fn(),
}));

vi.mock("../api/tasks", () => ({
  listOpenTasks: vi.fn(async () => ({ data: [] })),
}));

import {
  createNote,
  getTags,
  listNoteLists,
  listNotes,
  updateNote,
} from "../api/notes";
import { Notes } from "../pages/Notes";

const LISTS: NoteList[] = [
  {
    id: "l1",
    name: "Recipes",
    description: "",
    note_count: 2,
    linked_tasks: [],
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
  },
];

function makeNote(overrides: Partial<Note> = {}): Note {
  return {
    id: "n1",
    list_id: "l1",
    list_name: "Recipes",
    title: "Ramen",
    body: "",
    url: null,
    is_favourite: false,
    tags: ["tried", "good"],
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
    ...overrides,
  };
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <Notes />
    </QueryClientProvider>,
  );
}

describe("Notes page tags", () => {
  beforeEach(() => {
    vi.mocked(listNoteLists).mockResolvedValue(LISTS);
    vi.mocked(listNotes).mockResolvedValue([
      makeNote(),
      makeNote({ id: "n2", title: "Sourdough", tags: ["to-try"] }),
    ]);
    vi.mocked(getTags).mockResolvedValue([
      { tag: "tried", count: 2 },
      { tag: "to-try", count: 1 },
    ]);
    vi.mocked(createNote).mockResolvedValue(makeNote());
    vi.mocked(updateNote).mockResolvedValue(makeNote());
  });

  it("renders note tags as chips and filters when one is clicked", async () => {
    renderPage();
    await screen.findByText("Ramen");

    expect(screen.getByTestId("note-tag-n1-tried")).toHaveTextContent("#tried");

    fireEvent.click(screen.getByTestId("note-tag-n1-tried"));

    await waitFor(() =>
      expect(listNotes).toHaveBeenLastCalledWith(
        expect.objectContaining({ tags: ["tried"] }),
      ),
    );
    await waitFor(() =>
      expect(screen.getByTestId("note-tag-n1-tried")).toHaveAttribute(
        "aria-pressed",
        "true",
      ),
    );
  });

  it("adds and removes tags in the note editor", async () => {
    renderPage();
    await screen.findByText("Ramen");

    fireEvent.click(screen.getByRole("button", { name: /new note/i }));

    const tagInput = await screen.findByPlaceholderText(/Add a tag/i);
    fireEvent.change(tagInput, { target: { value: "tried" } });
    fireEvent.keyDown(tagInput, { key: "Enter" });

    expect(screen.getByTestId("note-editor-tags")).toHaveTextContent("tried");

    fireEvent.click(screen.getByRole("button", { name: /Remove tag tried/i }));
    expect(screen.queryByTestId("note-editor-tags")).not.toBeInTheDocument();

    fireEvent.change(tagInput, { target: { value: "good" } });
    fireEvent.keyDown(tagInput, { key: "Enter" });

    const titleInput = screen.getAllByRole("textbox")[0];
    fireEvent.change(titleInput, { target: { value: "New note" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() =>
      expect(createNote).toHaveBeenCalledWith(
        expect.objectContaining({ tags: ["good"] }),
      ),
    );
  });

  it("suggests existing tags and adds the exact tag when chosen", async () => {
    renderPage();
    await screen.findByText("Ramen");

    fireEvent.click(screen.getByRole("button", { name: /new note/i }));

    const tagInput = await screen.findByPlaceholderText(/Add a tag/i);
    fireEvent.change(tagInput, { target: { value: "tri" } });

    const suggestions = await screen.findByTestId("note-tag-suggestions");
    const suggestion = within(suggestions).getByRole("button", {
      name: "#tried",
    });

    fireEvent.mouseDown(suggestion);
    fireEvent.click(suggestion);

    expect(screen.getByTestId("note-editor-tags")).toHaveTextContent("tried");
  });
});
