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
import type { TaskResponse } from "../types/tasks";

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
  listOpenTasks: vi.fn(async () => ({ data: [], total: null })),
}));

const { listCommentsMock } = vi.hoisted(() => ({
  listCommentsMock: vi.fn(),
}));

vi.mock("../api/comments", () => ({
  listComments: listCommentsMock,
  createComment: vi.fn(),
  signUpload: vi.fn(),
  uploadFileToGcs: vi.fn(),
  finalizeAttachment: vi.fn(),
}));

import {
  createNote,
  deleteNote,
  getTags,
  linkNoteListTask,
  listNoteLists,
  listNotes,
  unlinkNoteListTask,
  updateNote,
} from "../api/notes";
import { listOpenTasks } from "../api/tasks";
import { Notes } from "../pages/Notes";

const LISTS: NoteList[] = [
  {
    id: "l1",
    name: "Recipes",
    description: "",
    note_count: 2,
    linked_tasks: [{ id: "t2", title: "Linked task" }],
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
  },
  {
    id: "l2",
    name: "Reading",
    description: "",
    note_count: 5,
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

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "t1",
    user_id: "u1",
    reference_number: 1000,
    title: "Bake bread",
    description: null,
    priority: 3,
    status: "open",
    due_date: null,
    goal_id: null,
    life_area: "personal",
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    comment_count: 0,
    sort_rank: 1000,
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

describe("Notes page", () => {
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
    vi.mocked(deleteNote).mockResolvedValue();
    vi.mocked(linkNoteListTask).mockResolvedValue();
    vi.mocked(unlinkNoteListTask).mockResolvedValue();
    vi.mocked(listOpenTasks).mockResolvedValue({ data: [], total: null });
    listCommentsMock.mockResolvedValue([]);
  });

  it("renders note cards through the shared NotesView renderer", async () => {
    renderPage();
    await screen.findByText("Ramen");

    const list = screen.getByTestId("note-list");
    expect(within(list).getByText("Ramen")).toBeInTheDocument();
    expect(within(list).getByText("Sourdough")).toBeInTheDocument();
    expect(within(list).getByTestId("note-tag-n1-tried")).toHaveTextContent(
      "#tried",
    );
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

  it("toggles a favourite from a note card", async () => {
    renderPage();
    await screen.findByText("Ramen");

    fireEvent.click(
      screen.getByRole("button", {
        name: /Add .*Ramen.* to favourites/,
      }),
    );

    await waitFor(() =>
      expect(updateNote).toHaveBeenCalledWith("n1", { is_favourite: true }),
    );
  });

  it("creates a note from the new-note editor", async () => {
    renderPage();
    await screen.findByText("Ramen");

    fireEvent.click(screen.getByRole("button", { name: /new note/i }));

    const titleInput = screen.getAllByRole("textbox")[0];
    fireEvent.change(titleInput, { target: { value: "New note" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() =>
      expect(createNote).toHaveBeenCalledWith(
        expect.objectContaining({
          list_id: "l1",
          title: "New note",
          is_favourite: false,
          tags: [],
        }),
      ),
    );
  });

  it("opens the note detail, not the popover editor, when a note is clicked", async () => {
    vi.mocked(listNotes).mockResolvedValue([
      makeNote({
        url: "https://example.com/ramen",
        comment_count: 2,
      }),
    ]);
    renderPage();
    fireEvent.click(await screen.findByText("Ramen"));

    const dialog = await screen.findByRole("dialog", { name: "Note: Ramen" });
    expect(within(dialog).getByTestId("note-detail-url")).toHaveAttribute(
      "href",
      "https://example.com/ramen",
    );
    expect(
      within(dialog).getByTestId("note-detail-tag-tried"),
    ).toHaveTextContent("#tried");
    // The comment thread (and its composer) lives inside the detail.
    expect(
      await within(dialog).findByPlaceholderText(/add a comment/i),
    ).toBeInTheDocument();
    expect(screen.queryByPlaceholderText(/add a tag/i)).not.toBeInTheDocument();
  });

  it("edits a note through the shared editor from the detail", async () => {
    renderPage();
    fireEvent.click(await screen.findByText("Ramen"));

    fireEvent.click(await screen.findByRole("button", { name: /^Edit$/i }));

    const titleInput = screen.getAllByRole("textbox")[0];
    expect(titleInput).toHaveValue("Ramen");
    fireEvent.change(titleInput, { target: { value: "Ramen v2" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() =>
      expect(updateNote).toHaveBeenCalledWith(
        "n1",
        expect.objectContaining({ title: "Ramen v2" }),
      ),
    );
  });

  it("deletes a note from the detail's shared editor", async () => {
    renderPage();
    fireEvent.click(await screen.findByText("Ramen"));

    fireEvent.click(await screen.findByRole("button", { name: /^Edit$/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Delete$/i }));

    await waitFor(() => expect(deleteNote).toHaveBeenCalledWith("n1"));
  });

  it("shows the comment count chip on a note card", async () => {
    vi.mocked(listNotes).mockResolvedValue([
      makeNote({ comment_count: 2 }),
      makeNote({ id: "n2", title: "Sourdough", comment_count: 0 }),
    ]);
    renderPage();
    await screen.findByText("Ramen");

    expect(screen.getByTestId("note-comment-count-n1")).toHaveTextContent(
      "2 comments",
    );
    expect(
      screen.queryByTestId("note-comment-count-n2"),
    ).not.toBeInTheDocument();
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

  it("links and unlinks a task from the list settings", async () => {
    vi.mocked(listOpenTasks).mockResolvedValue({
      data: [
        makeTask({ id: "t1", title: "Bake bread" }),
        makeTask({ id: "t2", title: "Linked task" }),
      ],
      total: null,
    });
    renderPage();
    await screen.findByText("Ramen");

    fireEvent.click(screen.getByRole("button", { name: "Edit list" }));
    const queryInput = await screen.findByPlaceholderText("Search tasks…");

    fireEvent.change(queryInput, { target: { value: "bake" } });
    fireEvent.click(await screen.findByRole("button", { name: /Bake bread/ }));

    await waitFor(() =>
      expect(linkNoteListTask).toHaveBeenCalledWith("l1", "t1"),
    );

    fireEvent.click(screen.getByRole("button", { name: "Unlink Linked task" }));

    await waitFor(() =>
      expect(unlinkNoteListTask).toHaveBeenCalledWith("l1", "t2"),
    );
  });

  it("switches lists from the heading and refetches that list's notes", async () => {
    renderPage();
    await screen.findByText("Ramen");
    expect(screen.queryByText("Your lists")).not.toBeInTheDocument();

    const heading = screen.getByRole("button", { name: /Recipes/ });
    expect(heading).toHaveAttribute("aria-haspopup", "listbox");
    expect(heading).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(heading);
    expect(heading).toHaveAttribute("aria-expanded", "true");

    const options = screen.getAllByRole("option");
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    expect(options[1]).toHaveAttribute("aria-selected", "false");

    vi.mocked(listNotes).mockResolvedValue([
      makeNote({ id: "n9", list_id: "l2", title: "Dune" }),
    ]);
    fireEvent.click(options[1]);

    await screen.findByText("Dune");
    expect(listNotes).toHaveBeenLastCalledWith(
      expect.objectContaining({ list_id: "l2" }),
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Reading" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("closes the switcher on Escape and returns focus to the heading", async () => {
    renderPage();
    await screen.findByText("Ramen");
    const heading = screen.getByRole("button", { name: /Recipes/ });
    fireEvent.click(heading);
    expect(screen.getByRole("listbox")).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(heading).toHaveFocus();
  });

  it("opens the new-list form from the switcher", async () => {
    renderPage();
    await screen.findByText("Ramen");

    fireEvent.click(screen.getByRole("button", { name: /Recipes/ }));
    fireEvent.click(screen.getByRole("button", { name: "+ New list" }));

    expect(await screen.findByText("New list")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create" })).toBeInTheDocument();
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("shows the linked task chip in the subtitle", async () => {
    renderPage();
    await screen.findByText("Ramen");

    expect(screen.getByText("↳ Linked task")).toBeInTheDocument();
  });
});
