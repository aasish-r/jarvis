import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SuggestionDetails } from "../../components/BellCard";
import { BellDropdown } from "../../components/BellDropdown";
import type { Suggestion } from "../../types/api";

const hooks = vi.hoisted(() => ({
  suggestions: [] as Suggestion[],
  inbox: [] as Array<{
    id: string;
    kind: string;
    title: string;
    body: string;
    deep_link: string | null;
    created_at: string;
    read_at: string | null;
  }>,
  markRead: vi.fn().mockResolvedValue(undefined),
  dismissNotification: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("../../hooks/useSuggestions", () => ({
  useSuggestions: () => ({
    suggestions: hooks.suggestions,
    count: hooks.suggestions.length,
    approve: vi.fn(),
    dismiss: vi.fn(),
    edit: vi.fn(),
  }),
}));

vi.mock("../../hooks/useNotificationInbox", () => ({
  useNotificationInbox: () => ({
    notifications: hooks.inbox,
    unreadCount: hooks.inbox.filter((notification) => !notification.read_at)
      .length,
    markRead: hooks.markRead,
    dismiss: hooks.dismissNotification,
  }),
}));

vi.mock("../../hooks/usePlanningSuggestions", () => ({
  usePlanningSuggestions: () => ({ data: hooks.suggestions.filter((s) => s.type === "task_update" || s.type === "tomorrow_candidate") }),
}));

afterEach(() => {
  hooks.suggestions = [];
  hooks.inbox = [];
  hooks.markRead.mockClear();
  hooks.dismissNotification.mockClear();
});

function LocationPath() {
  return <p>{useLocation().pathname + useLocation().search}</p>;
}

function make(over: Partial<Suggestion>): Suggestion {
  return {
    id: "s1",
    type: "meal",
    body_text: "paneer bhurji",
    parsed_data: {
      meal_name: "paneer bhurji",
      total_kcal: 480,
      ingredients: [{ name: "paneer", qty: 200, unit: "g", kcal: 216 }],
    },
    goal_id: null,
    goal_name: null,
    input_source_id: "src-1",
    created_at: "2026-05-11T13:00:00Z",
    ...over,
  };
}

function wrap(children: React.ReactNode) {
  return <MemoryRouter>{children}</MemoryRouter>;
}

describe("BellCard new suggestion types", () => {
  it("renders meal totals and a Review on /fitness link", () => {
    render(
      wrap(
        <SuggestionDetails suggestion={make({})} />,
      ),
    );
    expect(screen.getByText(/480 kcal/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /review on \/fitness/i });
    expect(link.getAttribute("href")).toContain("/fitness?suggestion=s1");
  });

  it("renders weight summary", () => {
    render(
      wrap(
        <SuggestionDetails suggestion={make({
            type: "weight",
            parsed_data: { weight_kg: 72.4, date: "2026-05-11" },
          })} />,
      ),
    );
    expect(screen.getByText(/72.4 kg/)).toBeInTheDocument();
  });

  it("renders workout summary", () => {
    render(
      wrap(
        <SuggestionDetails suggestion={make({
            type: "workout",
            parsed_data: { exercise_name: "run", duration_minutes: 30 },
          })} />,
      ),
    );
    expect(screen.getByText(/run/)).toBeInTheDocument();
    expect(screen.getByText(/30/)).toBeInTheDocument();
  });

  it("renders fitness_milestone summary", () => {
    render(
      wrap(
        <SuggestionDetails suggestion={make({
            type: "fitness_milestone",
            parsed_data: { title: "First pull-up", category: "strength" },
          })} />,
      ),
    );
    expect(screen.getByText(/First pull-up/)).toBeInTheDocument();
  });
});

describe("BellDropdown", () => {
  it("mixes a weekly item with suggestions by newest timestamp", () => {
    hooks.inbox = [
      {
        id: "weekly-1",
        kind: "weekly_reflection_ready",
        title: "Your weekly reflection is ready",
        body: "Look back on your week.",
        deep_link: "/journal?date=2026-08-02",
        created_at: "2026-08-02T16:30:00Z",
        read_at: null,
      },
    ];
    hooks.suggestions = [make({ created_at: "2026-08-02T16:00:00Z" })];

    render(
      <MemoryRouter>
        <BellDropdown />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByLabelText(/Notifications/));

    const weeklyItem = screen.getAllByRole("article")[0];
    expect(weeklyItem).toHaveTextContent("Your weekly reflection is ready");
    expect(
      within(weeklyItem).queryByRole("button", { name: /Approve/i }),
    ).not.toBeInTheDocument();
  });

  it("keeps the bell dropdown within a narrow viewport", () => {
    hooks.suggestions = [make({})];
    render(
      <MemoryRouter>
        <BellDropdown />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByLabelText(/Notifications/));

    expect(screen.getByText("Notifications").parentElement?.parentElement).toHaveClass(
      "max-w-[calc(100vw-2rem)]",
    );
  });

  it("marks a weekly item read before following its journal link", async () => {
    hooks.inbox = [
      {
        id: "weekly-1",
        kind: "weekly_reflection_ready",
        title: "Your weekly reflection is ready",
        body: "Look back on your week.",
        deep_link: "/journal?date=2026-08-02",
        created_at: "2026-08-02T16:30:00Z",
        read_at: null,
      },
    ];

    render(
      <MemoryRouter initialEntries={["/"]}>
        <BellDropdown />
        <LocationPath />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(
      screen.getByRole("button", { name: "Your weekly reflection is ready" }),
    );

    await waitFor(() =>
      expect(screen.getByText("/journal?date=2026-08-02")).toBeInTheDocument(),
    );
    expect(hooks.markRead).toHaveBeenCalledWith("weekly-1");
  });

  it("dismisses a notification without opening it", async () => {
    hooks.inbox = [{
      id: "weekly-1", kind: "weekly_reflection_ready", title: "Your weekly reflection is ready",
      body: "Look back on your week.", deep_link: "/journal?date=2026-08-02",
      created_at: "2026-08-02T16:30:00Z", read_at: null,
    }];
    render(<MemoryRouter><BellDropdown /></MemoryRouter>);
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(screen.getByRole("button", { name: /dismiss weekly reflection/i }));

    await waitFor(() => expect(hooks.dismissNotification).toHaveBeenCalledWith("weekly-1"));
    expect(hooks.markRead).not.toHaveBeenCalled();
    expect(screen.queryByText("Dismiss")).not.toBeInTheDocument();
  });

  it("opens a suggestion in a review modal instead of expanding it in the bell", () => {
    hooks.suggestions = [make({ type: "task", body_text: "Call amma" })];

    render(
      <MemoryRouter>
        <BellDropdown />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByLabelText(/Notifications/));
    fireEvent.click(screen.getByRole("button", { name: "task: Call amma" }));

    expect(screen.getByRole("dialog", { name: /review task suggestion/i })).toBeInTheDocument();
    expect(screen.getByText("Call amma")).toBeInTheDocument();
  });

  it("returns focus to the bell after closing a review modal", async () => {
    hooks.suggestions = [make({ type: "task", body_text: "Call amma" })];
    render(
      <MemoryRouter>
        <BellDropdown />
      </MemoryRouter>,
    );
    const bell = screen.getByLabelText(/Notifications/);
    fireEvent.click(bell);
    fireEvent.click(screen.getByRole("button", { name: "task: Call amma" }));
    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(bell).toHaveFocus());
  });
});
