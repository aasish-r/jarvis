import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  NoteListView,
  type NoteListViewItem,
  type NoteListViewPayload,
} from "../viewComponents/NoteListView";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import {
  getViewComponent,
  getViewComponentForm,
} from "../viewComponents/registry";
import "../viewComponents";

const NOTES: NoteListViewItem[] = [
  {
    id: "i1",
    list_id: "l1",
    list_name: "Date notes",
    title: "Pottery class on Lavelle Road",
    body: "Saturday afternoon, beginner-friendly.",
    url: null,
    is_favourite: true,
    tags: ["tried"],
  },
  {
    id: "i2",
    list_id: "l1",
    list_name: "Date notes",
    title: "Try the new ramen place",
    body: "",
    url: null,
    is_favourite: false,
  },
];

const PAYLOAD: NoteListViewPayload = {
  query: "date",
  list_name: "Date notes",
  matched: true,
  total: 2,
  lists: [{ id: "l1", name: "Date notes", count: 2 }],
  notes: NOTES,
};

describe("notes.list View Component", () => {
  it("renders favourites with a gold star", () => {
    render(<ViewComponentHost componentId="notes.list" payload={PAYLOAD} />);

    expect(screen.getByTestId("notes-list-view")).toHaveTextContent(
      "Pottery class on Lavelle Road",
    );
    expect(screen.getByTestId("note-star-i1")).toHaveTextContent("★");
    expect(screen.queryByTestId("note-star-i2")).not.toBeInTheDocument();
  });

  it("shows a quiet empty state when nothing matched", () => {
    render(
      <ViewComponentHost
        componentId="notes.list"
        payload={{
          query: "gift",
          list_name: null,
          matched: false,
          total: 0,
          lists: [],
          notes: [],
        }}
      />,
    );

    expect(screen.getByText(/Nothing of yours matched/i)).toBeInTheDocument();
  });

  it("renders tags as chips", () => {
    render(
      <NoteListView
        payload={{
          matched: true,
          total: 1,
          lists: [],
          notes: [
            {
              id: "i1",
              list_id: "l1",
              list_name: "Recipes",
              title: "Ramen",
              body: null,
              url: null,
              is_favourite: false,
              tags: ["tried", "good"],
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("note-tag-i1-tried")).toHaveTextContent("#tried");
    expect(screen.getByTestId("note-tag-i1-good")).toHaveTextContent("#good");
  });

  it("shows the URL link and the comment count chip on the read-only Pane", () => {
    render(
      <ViewComponentHost
        componentId="notes.list"
        payload={{
          matched: true,
          total: 1,
          lists: [],
          notes: [
            {
              id: "i1",
              list_id: "l1",
              list_name: "Recipes",
              title: "Ramen",
              body: null,
              url: "https://example.com/ramen",
              is_favourite: false,
              tags: [],
              comment_count: 2,
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("note-url-i1")).toHaveAttribute(
      "href",
      "https://example.com/ramen",
    );
    expect(screen.getByTestId("note-comment-count-i1")).toHaveTextContent(
      "2 comments",
    );
  });

  it("registers as a both-form component with no capability actions", () => {
    expect(getViewComponent("notes.list")).toBeDefined();
    expect(getViewComponentForm("notes.list")).toBe("both");
    // The Pane's contract stops at reading: no action may be invoked from it.
    expect(getViewComponent("notes.list")?.actions).toBeUndefined();
  });

  it("draws its cards through the shared NotesView renderer", () => {
    render(<ViewComponentHost componentId="notes.list" payload={PAYLOAD} />);

    // `NoteListView` is only the payload adapter; this is the same renderer
    // `/notes` mounts (see `components/NotesView.tsx`).
    expect(
      within(screen.getByTestId("notes-list-view")).getByTestId("note-list"),
    ).toHaveTextContent("Pottery class on Lavelle Road");
  });

  it("keeps the Pane read-only: no write affordances", () => {
    render(<ViewComponentHost componentId="notes.list" payload={PAYLOAD} />);

    // A Pane host injects no create/edit/delete affordance.
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText(/new note/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^delete$/i)).not.toBeInTheDocument();
    // Tags are information here, not a filter control.
    expect(screen.getByTestId("note-tag-i1-tried")).not.toHaveAttribute(
      "aria-pressed",
    );
    // The star is a status mark, not a favourite write.
    expect(screen.getByTestId("note-star-i1")).toHaveAttribute("role", "img");
    // The search payload carries no `created_at`, so no "Added" line renders.
    expect(screen.queryByText(/^Added /)).not.toBeInTheDocument();
  });

  it("lets a Workspace host inject onEdit into the same renderer", () => {
    const onEdit = vi.fn();
    render(
      <ViewComponentHost
        componentId="notes.list"
        form="workspace"
        payload={PAYLOAD}
        onEdit={onEdit}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", {
        name: /Pottery class on Lavelle Road/,
      }),
    );

    expect(onEdit).toHaveBeenCalledWith(NOTES[0]);
  });

  it("suppresses Workspace-only affordances in the Pane form", () => {
    const onEdit = vi.fn();
    render(
      <ViewComponentHost
        componentId="notes.list"
        payload={PAYLOAD}
        onEdit={onEdit}
      />,
    );

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
