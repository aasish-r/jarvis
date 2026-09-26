import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NoteListView } from "../viewComponents/NoteListView";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import {
  getViewComponent,
  getViewComponentForm,
} from "../viewComponents/registry";
import "../viewComponents";

describe("notes.list View Component", () => {
  it("renders favourites with a gold star", () => {
    render(
      <ViewComponentHost
        componentId="notes.list"
        payload={{
          query: "date",
          list_name: "Date notes",
          matched: true,
          total: 2,
          lists: [{ id: "l1", name: "Date notes", count: 2 }],
          notes: [
            {
              id: "i1",
              list_id: "l1",
              list_name: "Date notes",
              title: "Pottery class on Lavelle Road",
              body: "Saturday afternoon, beginner-friendly.",
              url: null,
              is_favourite: true,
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
          ],
        }}
      />,
    );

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

  it("registers as a both-form component", () => {
    expect(getViewComponent("notes.list")).toBeDefined();
    expect(getViewComponentForm("notes.list")).toBe("both");
  });
});
