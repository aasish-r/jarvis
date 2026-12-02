import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { Outlet } from "react-router-dom";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConversationEvent } from "../../types/conversation";
import type { HealthCardData, HealthPage } from "../../types/healthPage";

const mocks = vi.hoisted(() => ({
  getHealthPage: vi.fn(),
  placeHealthCard: vi.fn(),
  streamTurn: vi.fn(),
  profile: {
    profiles: [] as unknown[],
    profileUserId: undefined as string | undefined,
    profile: undefined as unknown,
    role: "owner" as string,
    setProfileUserId: vi.fn(),
  },
}));

vi.mock("../../api/healthPage", () => ({
  getHealthPage: mocks.getHealthPage,
  placeHealthCard: mocks.placeHealthCard,
}));
vi.mock("../../api/conversation", () => ({
  getConversation: vi.fn(async () => ({
    id: "c1",
    status: "active",
    messages: [],
  })),
  streamTurn: mocks.streamTurn,
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: () => mocks.profile,
  HealthProfileProvider: ({ children }: { children: React.ReactNode }) =>
    children,
}));
// The card's own render belongs to its component tests; the page only passes props.
vi.mock("../../components/health/HealthCard", () => ({
  HealthCard: ({
    card,
    onPlace,
  }: {
    card: HealthCardData;
    onPlace?: (p: { pinned?: boolean; hidden?: boolean }) => void;
  }) => (
    <article aria-label={card.title}>
      <h2>{card.title}</h2>
      <button onClick={() => onPlace?.({ pinned: true })}>
        Pin {card.title}
      </button>
      <button onClick={() => onPlace?.({ hidden: true })}>
        Hide {card.title}
      </button>
    </article>
  ),
}));

import { Health } from "../../pages/Health";
import { useConversation } from "../../hooks/useConversation";
import App from "../../App";

const auth = vi.hoisted(() => ({ user: { id: "u1", name: "Test" } }));
vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({
    user: auth.user,
    loading: false,
    error: null,
    retry: vi.fn(),
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    mustChangePassword: false,
    requestPasswordReset: vi.fn(),
    changePassword: vi.fn(),
  }),
}));
vi.mock("../../components/AppShell", () => ({
  AppShell: () => <Outlet />,
}));
vi.mock("../../pages/MentalHealth", () => ({
  MentalHealth: () => <h1>Focus blocks</h1>,
}));

function card(key: string, title: string, extra: Partial<HealthCardData> = {}) {
  return {
    key,
    kind: "weight",
    title,
    value: null,
    sentence: null,
    chart: null,
    footer: [],
    empty_line: null,
    chip: null,
    pinned: false,
    needs_attention: false,
    last_activity: null,
    goal: null,
    ...extra,
  } as HealthCardData;
}

function page(extra: Partial<HealthPage> = {}): HealthPage {
  return {
    owner_id: "u1",
    is_owner: true,
    generated_at: "2026-12-02T08:00:00Z",
    needs_attention: [],
    today: [],
    cards: [],
    hidden: [],
    resolved: [],
    day_one: false,
    prompts: [],
    ...extra,
  };
}

function renderPage(
  client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  }),
) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/health"]}>
        <Routes>
          <Route path="/health" element={<Health />} />
          <Route path="/health/access" element={<h1>Sharing page</h1>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Health page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.profile.profiles = [];
    mocks.profile.profileUserId = undefined;
    mocks.profile.profile = undefined;
    mocks.profile.role = "owner";
    mocks.placeHealthCard.mockResolvedValue(undefined);
  });

  it("is one column with no text box, Capture button or pending-meal card, and omits Needs attention when empty (AC3, AC9)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        today: [{ text: "72.4 kg", card_key: "weight" }],
        cards: [card("weight", "Weight")],
      }),
    );
    renderPage();

    expect(
      await screen.findByRole("article", { name: "Weight" }),
    ).toBeVisible();
    expect(screen.getByLabelText("Today")).toHaveTextContent("72.4 kg");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /capture/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/log concern/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/trends/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
  });

  it("shows at most 3 Needs attention rows, each linking to its card or visit brief (AC9)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        needs_attention: [
          {
            text: "Knee ache: 3 episodes this week",
            card_key: "condition:k",
            brief_id: null,
          },
          {
            text: "Cardiology Friday: brief ready",
            card_key: null,
            brief_id: "b1",
          },
          { text: "Weight is behind pace", card_key: "weight", brief_id: null },
          { text: "A fourth row", card_key: "sleep", brief_id: null },
        ],
        cards: [card("condition:k", "Knee ache"), card("weight", "Weight")],
      }),
    );
    renderPage();

    const section = await screen.findByRole("region", {
      name: "Needs attention",
    });
    expect(section).toHaveTextContent("Knee ache: 3 episodes this week");
    expect(section).not.toHaveTextContent("A fourth row");
    expect(
      screen.getByRole("link", { name: "Cardiology Friday: brief ready" }),
    ).toHaveAttribute("href", "/health/visit-brief?brief=b1");
    expect(
      screen.getByRole("button", { name: "Weight is behind pace" }),
    ).toBeVisible();
  });

  it("renders cards in the order the page read model returns them (AC8)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        cards: [
          card("sleep", "Sleep"),
          card("weight", "Weight"),
          card("food", "Food"),
        ],
      }),
    );
    renderPage();
    await screen.findByRole("article", { name: "Sleep" });
    expect(
      screen.getAllByRole("article").map((el) => el.getAttribute("aria-label")),
    ).toEqual(["Sleep", "Weight", "Food"]);
  });

  it("Pin puts a card first, Hide names it on the Hidden line, and Show brings it back (AC7)", async () => {
    let state = page({
      cards: [card("weight", "Weight"), card("sleep", "Sleep")],
    });
    mocks.getHealthPage.mockImplementation(async () => state);
    mocks.placeHealthCard.mockImplementation(
      async (
        key: string,
        placement: { pinned?: boolean; hidden?: boolean },
      ) => {
        const all = [
          ...state.cards,
          ...state.hidden.map((h) => card(h.key, h.title)),
        ];
        if (placement.pinned) {
          const pinned = all.find((c) => c.key === key)!;
          state = page({
            cards: [
              { ...pinned, pinned: true },
              ...all.filter((c) => c.key !== key),
            ],
          });
        } else if (placement.hidden === true) {
          const gone = all.find((c) => c.key === key)!;
          state = page({
            cards: all.filter((c) => c.key !== key),
            hidden: [{ key, title: gone.title }],
          });
        } else {
          state = page({ cards: all });
        }
      },
    );
    renderPage();
    await screen.findByRole("article", { name: "Weight" });

    fireEvent.click(screen.getByRole("button", { name: "Pin Sleep" }));
    await waitFor(() =>
      expect(screen.getAllByRole("article")[0].getAttribute("aria-label")).toBe(
        "Sleep",
      ),
    );
    expect(mocks.placeHealthCard).toHaveBeenCalledWith(
      "sleep",
      { pinned: true },
      undefined,
    );

    fireEvent.click(screen.getByRole("button", { name: "Hide Weight" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("article", { name: "Weight" }),
      ).not.toBeInTheDocument(),
    );
    expect(screen.getByText(/Hidden: Weight/)).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Show Weight" }));
    expect(
      await screen.findByRole("article", { name: "Weight" }),
    ).toBeVisible();
    expect(screen.queryByText(/Hidden:/)).not.toBeInTheDocument();
  });

  it("shows the Resolved line under the cards (AC14)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({
        cards: [card("weight", "Weight")],
        resolved: ["Tension headache", "Sore wrist"],
      }),
    );
    renderPage();
    expect(
      await screen.findByText("Resolved: Tension headache, Sore wrist"),
    ).toBeVisible();
  });

  it("shows only the day-one card with examples and a Health Connect link when there is no data (AC10)", async () => {
    mocks.getHealthPage.mockResolvedValue(page({ day_one: true }));
    renderPage();

    expect(await screen.findByLabelText("Get started")).toBeVisible();
    expect(screen.getByText(/Had oats and coffee/)).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Health Connect" }),
    ).toHaveAttribute("href", "/settings/connections");
    expect(screen.queryByLabelText("Today")).not.toBeInTheDocument();
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("shows a first-of-its-kind card from a Conversation turn without remounting the page (AC11)", async () => {
    let state = page({ day_one: true });
    mocks.getHealthPage.mockImplementation(async () => state);
    mocks.streamTurn.mockImplementation(
      async (_message: string, onEvent: (e: ConversationEvent) => void) => {
        // The turn logs a first weigh-in and declares the `fitness` Effect.
        state = page({
          cards: [card("weight", "Weight")],
          today: [{ text: "72.4 kg", card_key: "weight" }],
        });
        onEvent({ type: "data_changed", effects: ["fitness"] });
      },
    );

    let send!: (message: string) => Promise<void>;
    function Harness() {
      send = useConversation().send;
      return <Health />;
    }
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { container } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <Harness />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByLabelText("Get started")).toBeVisible();
    const pageRoot = container.firstElementChild;

    await act(async () => {
      await send("weighed 72.4 kg this morning");
    });

    expect(
      await screen.findByRole("article", { name: "Weight" }),
    ).toBeVisible();
    expect(screen.queryByLabelText("Get started")).not.toBeInTheDocument();
    // Same DOM node: the page was refreshed in place, not remounted.
    expect(container.firstElementChild).toBe(pageRoot);
  });

  it("switches the profile pill to a family member's shared record and reaches sharing management (AC13)", async () => {
    mocks.profile.profiles = [
      { user_id: "u1", name: "Aram", role: "owner", period_role: "none" },
      { user_id: "u2", name: "Maya", role: "viewer", period_role: "none" },
    ];
    mocks.profile.profileUserId = "u2";
    mocks.profile.profile = mocks.profile.profiles[1];
    mocks.profile.role = "viewer";
    mocks.getHealthPage.mockResolvedValue(
      page({
        owner_id: "u2",
        is_owner: false,
        cards: [card("condition:c", "Migraine")],
      }),
    );
    renderPage();

    expect(
      await screen.findByRole("article", { name: "Migraine" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("article", { name: "Weight" }),
    ).not.toBeInTheDocument();
    expect(mocks.getHealthPage).toHaveBeenCalledWith("u2");

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    fireEvent.click(
      await screen.findByRole("menuitem", { name: "Your health" }),
    );
    expect(mocks.profile.setProfileUserId).toHaveBeenCalledWith("u1");

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Sharing…" }));
    expect(
      await screen.findByRole("heading", { name: "Sharing page" }),
    ).toBeVisible();
  });

  it("fits a narrow viewport: one shrinkable column with no fixed width (AC15)", async () => {
    mocks.getHealthPage.mockResolvedValue(
      page({ cards: [card("weight", "Weight")] }),
    );
    const { container } = renderPage();
    await screen.findByRole("article", { name: "Weight" });
    const column = container.firstElementChild as HTMLElement;
    expect(column.className).toContain("max-w-[720px]");
    expect(column.className).toContain("min-w-0");
    expect(column.className).toContain("w-full");
    expect(column.className).not.toMatch(/(^|\s)(w-\[|min-w-\[)/);
  });
});

describe("old links", () => {
  beforeEach(() => {
    mocks.getHealthPage.mockResolvedValue(page({ day_one: true }));
  });

  it("/fitness lands on /health (AC2)", async () => {
    window.history.pushState({}, "", "/fitness");
    render(<App />);
    expect(await screen.findByLabelText("Get started")).toBeVisible();
    expect(window.location.pathname).toBe("/health");
  });

  it("/mental-health lands on /focus, which renders the Mental page unchanged (AC1, AC2)", async () => {
    window.history.pushState({}, "", "/mental-health");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "Focus blocks" }),
    ).toBeVisible();
    expect(window.location.pathname).toBe("/focus");
  });

  it("keeps the query on the way (?profile=, ?date= survive the redirect)", async () => {
    window.history.pushState({}, "", "/fitness?date=2026-11-30#top");
    render(<App />);
    expect(await screen.findByLabelText("Get started")).toBeVisible();
    expect(window.location.pathname).toBe("/health");
    expect(window.location.search).toContain("date=2026-11-30");
    expect(window.location.hash).toBe("#top");
  });
});
