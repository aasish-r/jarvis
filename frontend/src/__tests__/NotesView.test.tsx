import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { NotesView, type NoteViewItem } from "../components/NotesView";

const NOTE: NoteViewItem = {
  id: "n1",
  title: "Ramen",
  body: "Broth first.",
  url: "https://example.com/ramen",
  is_favourite: true,
  tags: ["tried", "good"],
  created_at: "2026-09-01T00:00:00Z",
};

describe("NotesView — the one Notes renderer", () => {
  it("renders a note's title, body, link, date, favourite and tags", () => {
    render(<NotesView notes={[NOTE]} />);

    expect(screen.getByText("Ramen")).toBeInTheDocument();
    expect(screen.getByText("Broth first.")).toBeInTheDocument();
    expect(screen.getByText("https://example.com/ramen")).toBeInTheDocument();
    expect(screen.getByText(/Added/)).toBeInTheDocument();
    expect(screen.getByTestId("note-star-n1")).toHaveTextContent("★");
    expect(screen.getByTestId("note-tag-n1-tried")).toHaveTextContent("#tried");
    expect(screen.getByTestId("note-tag-n1-good")).toHaveTextContent("#good");
  });

  it("preserves the line breaks in a note body", () => {
    // Notes saved from a conversation (or typed by hand) use blank lines,
    // numbered steps and "-" bullets. Collapsing whitespace turns the whole
    // note into one wall of text — the bug this guards.
    const body = [
      "Three buckets:",
      "1. Become indispensable at work.",
      "2. Upskill.",
      "",
      "Open questions:",
      "- music",
      "- Jarvis",
    ].join("\n");
    render(<NotesView notes={[{ ...NOTE, body }]} />);

    const rendered = screen.getByText(/Three buckets:/);
    expect(rendered.textContent).toBe(body);
    expect(rendered).toHaveClass("whitespace-pre-line");
  });

  it("renders read-only when the host injects no affordances", () => {
    render(<NotesView notes={[NOTE]} />);

    // No favourite write, no tag filter, no edit form.
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByTestId("note-tag-n1-tried")).not.toHaveAttribute(
      "aria-pressed",
    );
    expect(screen.getByTestId("note-star-n1")).toHaveAttribute("role", "img");
  });

  it("wires the page's write affordances onto the same card", () => {
    const onToggleFavourite = vi.fn();
    const onToggleTag = vi.fn();
    const onEdit = vi.fn();
    render(
      <NotesView
        notes={[NOTE]}
        selectedTags={["TRIED"]}
        onToggleFavourite={onToggleFavourite}
        onToggleTag={onToggleTag}
        onEdit={onEdit}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", {
        name: /Remove .*Ramen.* from favourites/,
      }),
    );
    expect(onToggleFavourite).toHaveBeenCalledWith(NOTE);

    fireEvent.click(screen.getByTestId("note-tag-n1-tried"));
    expect(onToggleTag).toHaveBeenCalledWith("tried");
    // The active tag is case-insensitive against the page's filter.
    expect(screen.getByTestId("note-tag-n1-tried")).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByText("Ramen"));
    expect(onEdit).toHaveBeenCalledWith(NOTE, expect.anything());
  });
});
