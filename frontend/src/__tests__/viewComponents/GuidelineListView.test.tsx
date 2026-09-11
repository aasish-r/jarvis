import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import "../../viewComponents";

describe("guidelines.list View Component", () => {
  it("renders guidelines from a typed payload", () => {
    render(
      <ViewComponentHost
        componentId="guidelines.list"
        payload={{
          guidelines: [
            {
              id: "gl1",
              text: "No deep work after 6pm",
              is_hard: true,
              dow_mask: "MTWTF--",
              status: "active",
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("guidelines-list-view")).toHaveTextContent(
      "No deep work after 6pm",
    );
    expect(screen.getByText("Applies weekdays")).toBeInTheDocument();
    expect(screen.getByText("hard")).toBeInTheDocument();
  });

  it("renders an empty state", () => {
    render(
      <ViewComponentHost componentId="guidelines.list" payload={{ guidelines: [] }} />,
    );
    expect(screen.getByText(/No guidelines to show/i)).toBeInTheDocument();
  });
});
