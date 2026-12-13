import type { ComponentProps } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { NoteDetailModal } from "../../components/NoteDetailModal";
import type { Note, NoteList } from "../../types/notes";

const { listCommentsMock } = vi.hoisted(() => ({
  listCommentsMock: vi.fn(),
}));

vi.mock("../../api/comments", () => ({
  listComments: listCommentsMock,
  createComment: vi.fn(),
  signUpload: vi.fn(),
  uploadFileToGcs: vi.fn(),
  finalizeAttachment: vi.fn(),
  deleteComment: vi.fn(),
  updateComment: vi.fn(),
  viewUrl: vi.fn(async () => ({
    url: "https://example.com/photo.jpg",
    expires_at: "2026-09-01T01:00:00Z",
  })),
}));

const LISTS: NoteList[] = [
  {
    id: "l1",
    name: "Recipes",
    description: "",
    note_count: 1,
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
    body: "Broth first.\nThen noodles.",
    url: "https://example.com/ramen",
    is_favourite: true,
    tags: ["tried", "good"],
    created_at: "2026-09-01T00:00:00Z",
    updated_at: "2026-09-01T00:00:00Z",
    comment_count: 2,
    ...overrides,
  };
}

function renderDetail(
  props: Partial<ComponentProps<typeof NoteDetailModal>> = {},
) {
  return render(
    <NoteDetailModal
      note={makeNote()}
      lists={LISTS}
      tagVocabulary={[{ tag: "tried", count: 2 }]}
      pending={false}
      onClose={vi.fn()}
      onSave={vi.fn().mockResolvedValue(true)}
      onDelete={vi.fn().mockResolvedValue(true)}
      {...props}
    />,
  );
}

describe("NoteDetailModal", () => {
  it("shows the full note: title, body with line breaks, link, tags, favourite and date", () => {
    listCommentsMock.mockResolvedValue([]);
    renderDetail();

    const dialog = screen.getByRole("dialog", { name: "Note: Ramen" });
    expect(dialog).toHaveTextContent("Ramen");
    const body = screen.getByTestId("note-detail-body");
    expect(body.textContent).toBe("Broth first.\nThen noodles.");
    expect(body).toHaveClass("whitespace-pre-line");
    expect(screen.getByTestId("note-detail-url")).toHaveAttribute(
      "href",
      "https://example.com/ramen",
    );
    expect(screen.getByTestId("note-detail-tag-tried")).toHaveTextContent(
      "#tried",
    );
    expect(screen.getByText(/Added/)).toBeInTheDocument();
    expect(screen.getByText("★ Favourite")).toBeInTheDocument();
  });

  it("reads the comment thread for the note parent", async () => {
    listCommentsMock.mockResolvedValue([
      {
        id: "c1",
        task_id: null,
        note_id: "n1",
        body: "Added a photo of the broth.",
        source: "web",
        ai_confidence: null,
        created_at: "2026-09-01T00:00:00Z",
        updated_at: "2026-09-01T00:00:00Z",
        attachments: [],
      },
    ]);
    renderDetail();

    expect(
      await screen.findByText("Added a photo of the broth."),
    ).toBeInTheDocument();
    expect(listCommentsMock).toHaveBeenLastCalledWith({ noteId: "n1" });
  });

  it("edits the note through the shared NoteEditor", async () => {
    listCommentsMock.mockResolvedValue([]);
    const onSave = vi.fn().mockResolvedValue(true);
    renderDetail({ onSave });

    fireEvent.click(screen.getByRole("button", { name: /^Edit$/i }));
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();

    const titleInput = screen.getAllByRole("textbox")[0];
    expect(titleInput).toHaveValue("Ramen");
    fireEvent.change(titleInput, { target: { value: "Ramen v2" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          list_id: "l1",
          title: "Ramen v2",
          is_favourite: true,
          tags: ["tried", "good"],
        }),
      ),
    );
    // A successful save returns to the read view without closing the detail.
    expect(
      await screen.findByRole("button", { name: /^Edit$/i }),
    ).toBeInTheDocument();
  });

  it("keeps the editor open when the save fails", async () => {
    listCommentsMock.mockResolvedValue([]);
    const onSave = vi.fn().mockResolvedValue(false);
    renderDetail({ onSave });

    fireEvent.click(screen.getByRole("button", { name: /^Edit$/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));

    await waitFor(() => expect(onSave).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });

  it("deletes the note from the detail", async () => {
    listCommentsMock.mockResolvedValue([]);
    const onDelete = vi.fn().mockResolvedValue(true);
    renderDetail({ onDelete });

    fireEvent.click(screen.getByRole("button", { name: /^Delete note$/i }));

    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it("shows the page error inside the detail", () => {
    listCommentsMock.mockResolvedValue([]);
    renderDetail({ error: "That didn’t save. Try again." });

    expect(screen.getByRole("alert")).toHaveTextContent(
      "That didn’t save. Try again.",
    );
  });
});
