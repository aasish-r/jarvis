import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TopNav } from "../components/TopNav";
import { ToastProvider } from "../ui";
import "../viewComponents";

vi.mock("../hooks/useDayPlan", () => ({
  useDayPlan: () => ({
    dayPlan: undefined,
    loading: false,
    error: null,
    refetch: vi.fn(),
  }),
}));

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="path">{location.pathname}</span>;
}

function renderNav(
  props: Partial<React.ComponentProps<typeof TopNav>> = {},
  entry = "/",
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const onLogout = props.onLogout ?? vi.fn();
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[entry]}>
          <TopNav
            userName="Test User"
            bellSlot={<div />}
            {...props}
            onLogout={onLogout}
          />
          <LocationProbe />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { onLogout };
}

describe("TopNav", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("keeps Journal in the Reflect menu and has no Learnings or Guidelines destination", () => {
    renderNav();

    fireEvent.click(screen.getByRole("button", { name: /menu/i }));

    expect(screen.getByRole("link", { name: "Journal" })).toHaveAttribute(
      "href",
      "/journal",
    );
    expect(
      screen.queryByRole("link", { name: "Learnings" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Guidelines" }),
    ).not.toBeInTheDocument();
  });

  it("does not expose Weekly summary in Reflect", () => {
    renderNav();

    fireEvent.click(screen.getByRole("button", { name: /menu/i }));

    expect(screen.queryByText("Weekly summary")).not.toBeInTheDocument();
  });

  it("shows one Health entry, and Focus under Reflect, not on the bar", () => {
    renderNav();

    const nav = screen.getByRole("navigation");
    const labels = Array.from(nav.querySelectorAll("a")).map((a) =>
      a.textContent?.replace(/\s*▾$/, "").trim(),
    );
    expect(labels).toEqual(["Reflect", "Health", "Planner", "Money"]);
    expect(screen.getByRole("link", { name: "Health" })).toHaveAttribute(
      "href",
      "/health",
    );
    fireEvent.mouseEnter(screen.getByRole("link", { name: /reflect/i }));
    expect(screen.getByRole("link", { name: "Journal" })).toHaveAttribute(
      "href",
      "/journal",
    );
    expect(screen.getByRole("link", { name: "Focus" })).toHaveAttribute(
      "href",
      "/focus",
    );
    for (const gone of ["Physical", "Mental", "Wholistic Health View"]) {
      expect(screen.queryByText(gone)).not.toBeInTheDocument();
    }

    fireEvent.mouseEnter(screen.getByRole("link", { name: /planner/i }));
    expect(screen.getByRole("link", { name: "Calendar" })).toHaveAttribute(
      "href",
      "/planner",
    );
    expect(screen.getByRole("link", { name: "Goals" })).toHaveAttribute(
      "href",
      "/goals",
    );
    expect(
      screen.queryByRole("link", { name: "Progress" }),
    ).not.toBeInTheDocument();
  });

  it("opens with a Home icon as its first item and no word Today", () => {
    renderNav({}, "/tasks");

    const header = screen.getByRole("banner");
    const home = screen.getByRole("link", { name: "Home" });
    expect(home).toHaveAttribute("href", "/");
    // First focusable item in the bar.
    expect(header.querySelector<HTMLElement>("a, button")).toBe(home);
    expect(screen.queryByText("Today")).not.toBeInTheDocument();
  });

  it("marks Home as the current page only on /, and opens it with one history step", () => {
    renderNav({}, "/tasks");
    const home = screen.getByRole("link", { name: "Home" });
    expect(home).not.toHaveAttribute("aria-current");

    fireEvent.click(home);

    expect(screen.getByTestId("path")).toHaveTextContent(/^\/$/);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("has no gear and no Jarvis toggle in the bar", () => {
    renderNav({ onOpenConversation: undefined });

    expect(
      screen.queryByRole("link", { name: /settings/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /jarvis/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByTitle("Settings")).not.toBeInTheDocument();
  });

  it("lists Settings then Log out in the name menu; Settings opens /settings and Log out signs out", () => {
    const { onLogout } = renderNav();

    fireEvent.click(screen.getByRole("button", { name: /Test User/ }));
    const items = screen.getAllByRole("menuitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "Settings",
      "Log out",
    ]);
    expect(screen.getByRole("separator")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("menuitem", { name: "Settings" }));
    expect(screen.getByTestId("path")).toHaveTextContent("/settings");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Test User/ }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Log out" }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it("moves focus into the name menu and returns it to the name on Escape", () => {
    renderNav();
    const name = screen.getByRole("button", { name: /Test User/ });

    fireEvent.click(name);
    expect(screen.getByRole("menuitem", { name: "Settings" })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("menuitem", { name: "Settings" }), {
      key: "ArrowDown",
    });
    expect(screen.getByRole("menuitem", { name: "Log out" })).toHaveFocus();

    fireEvent.keyDown(document.activeElement as HTMLElement, {
      key: "Escape",
    });

    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(name).toHaveFocus();
  });

  it("offers Settings, Log out and a Jarvis item once each in the mobile menu", () => {
    const onOpenConversation = vi.fn();
    const { onLogout } = renderNav({ onOpenConversation });

    fireEvent.click(screen.getByRole("button", { name: "Menu" }));

    expect(screen.getAllByRole("menuitem", { name: "Settings" })).toHaveLength(
      1,
    );
    expect(screen.getAllByRole("menuitem", { name: "Log out" })).toHaveLength(
      1,
    );
    fireEvent.click(screen.getByRole("menuitem", { name: "Jarvis" }));
    expect(onOpenConversation).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Log out" }));
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it("shows Money and Health without a caret and Reflect and Planner with one", () => {
    renderNav();
    const nav = screen.getByRole("navigation");

    for (const label of ["Money", "Health"]) {
      const link = within(nav).getByRole("link", { name: label });
      expect(link.textContent).not.toContain("▾");
      expect(link).not.toHaveAttribute("aria-expanded");
    }
    for (const label of ["Reflect", "Planner"]) {
      const link = within(nav).getByRole("link", { name: new RegExp(label) });
      expect(link.textContent).toContain("▾");
    }
  });
});
