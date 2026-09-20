import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import {
  getViewComponent,
  getViewComponentForm,
} from "../viewComponents/registry";
import "../viewComponents";

describe("ideas.list View Component", () => {
  it("renders favourites with a gold star", () => {
    render(
      <ViewComponentHost
        componentId="ideas.list"
        payload={{
          query: "date",
          list_name: "Date ideas",
          matched: true,
          total: 2,
          lists: [{ id: "l1", name: "Date ideas", count: 2 }],
          ideas: [
            {
              id: "i1",
              list_id: "l1",
              list_name: "Date ideas",
              title: "Pottery class on Lavelle Road",
              note: "Saturday afternoon, beginner-friendly.",
              url: null,
              is_favourite: true,
            },
            {
              id: "i2",
              list_id: "l1",
              list_name: "Date ideas",
              title: "Try the new ramen place",
              note: "",
              url: null,
              is_favourite: false,
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("ideas-list-view")).toHaveTextContent(
      "Pottery class on Lavelle Road",
    );
    expect(screen.getByTestId("idea-star-i1")).toHaveTextContent("★");
    expect(screen.queryByTestId("idea-star-i2")).not.toBeInTheDocument();
  });

  it("shows a quiet empty state when nothing matched", () => {
    render(
      <ViewComponentHost
        componentId="ideas.list"
        payload={{
          query: "gift",
          list_name: null,
          matched: false,
          total: 0,
          lists: [],
          ideas: [],
        }}
      />,
    );

    expect(screen.getByText(/Nothing of yours matched/i)).toBeInTheDocument();
  });

  it("registers as a both-form component", () => {
    expect(getViewComponent("ideas.list")).toBeDefined();
    expect(getViewComponentForm("ideas.list")).toBe("both");
  });
});
