import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { VerbDropdown } from "../../components/VerbDropdown";

function setup() {
  render(
    <MemoryRouter>
      <VerbDropdown
        label="Planner"
        defaultPath="/tasks"
        isActive={false}
        items={[
          { label: "Tasks", path: "/tasks" },
          { label: "Calendar", path: "/planner" },
          { label: "Goals", path: "/goals" },
        ]}
      />
    </MemoryRouter>,
  );
  return screen.getByRole("link", { name: /planner/i });
}

/** The open list of pages: a group named after its entry, holding links. */
const pages = () => within(screen.getByRole("group", { name: "Planner" }));

describe("VerbDropdown keyboard", () => {
  it("is a link that says its list of pages is collapsed until opened", () => {
    const entry = setup();
    // Site navigation is a disclosure, not an application menu.
    expect(entry).not.toHaveAttribute("aria-haspopup");
    expect(entry).toHaveAttribute("aria-expanded", "false");
    expect(entry).toHaveAttribute("href", "/tasks");
  });

  it("ArrowDown opens the menu and focuses the first item", () => {
    const entry = setup();
    entry.focus();
    fireEvent.keyDown(entry, { key: "ArrowDown" });
    expect(entry).toHaveAttribute("aria-expanded", "true");
    const list = screen.getByRole("group", { name: "Planner" });
    expect(entry).toHaveAttribute("aria-controls", list.id);
    expect(pages().getByRole("link", { name: "Tasks" })).toHaveFocus();
  });

  it("arrows move through every item and wrap", () => {
    const entry = setup();
    fireEvent.keyDown(entry, { key: "ArrowDown" });
    const items = pages().getAllByRole("link");
    expect(items).toHaveLength(3);
    fireEvent.keyDown(items[0], { key: "ArrowDown" });
    expect(items[1]).toHaveFocus();
    fireEvent.keyDown(items[1], { key: "End" });
    expect(items[2]).toHaveFocus();
    fireEvent.keyDown(items[2], { key: "ArrowDown" });
    expect(items[0]).toHaveFocus();
    fireEvent.keyDown(items[0], { key: "ArrowUp" });
    expect(items[2]).toHaveFocus();
    fireEvent.keyDown(items[2], { key: "Home" });
    expect(items[0]).toHaveFocus();
  });

  it("Escape closes the menu and returns focus to the entry", () => {
    const entry = setup();
    fireEvent.keyDown(entry, { key: "ArrowDown" });
    fireEvent.keyDown(pages().getByRole("link", { name: "Tasks" }), {
      key: "Escape",
    });
    expect(screen.queryByRole("group")).not.toBeInTheDocument();
    expect(entry).toHaveAttribute("aria-expanded", "false");
    expect(entry).toHaveFocus();
  });

  it("hover still opens the menu", () => {
    const entry = setup();
    fireEvent.mouseEnter(entry);
    expect(entry).toHaveAttribute("aria-expanded", "true");
    expect(pages().getByRole("link", { name: "Goals" })).toHaveAttribute(
      "href",
      "/goals",
    );
  });
});
