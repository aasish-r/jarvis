import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import Settings from "../../pages/Settings";

// The page is a composition: each panel and the state-line hook are mocked so
// this suite pins the page's own structure — the rail, which section shows,
// and the addresses — without data-mocking soup.
vi.mock("../../hooks/useSettingsSectionStates", () => ({
  useSettingsSectionStates: () => ({
    you: "Not set up",
    memory: "3 things · Learning on",
  }),
}));
vi.mock("../../components/OAuthCallbackToast", () => ({
  OAuthCallbackToast: () => <div data-testid="oauth-toast" />,
}));
vi.mock("../../components/ProfileForm", () => ({
  ProfileForm: () => <div data-testid="profile-form" />,
}));
vi.mock("../../components/ConsentPanel", () => ({
  ConsentPanel: () => <div data-testid="consent-panel" />,
}));
vi.mock("../../components/CoachMethodsPanel", () => ({
  CoachMethodsPanel: () => <div data-testid="coach-methods-panel" />,
}));
vi.mock("../../components/NotificationsPanel", () => ({
  NotificationsPanel: () => <div data-testid="notifications-panel" />,
}));
vi.mock("../../components/GoogleCalendarPanel", () => ({
  GoogleCalendarPanel: () => <div data-testid="gcal-panel" />,
}));
vi.mock("../../components/MemoryPanel", () => ({
  MemoryPanel: () => <div data-testid="memory-panel" />,
}));
vi.mock("../../components/WellbeingBrowserCard", () => ({
  WellbeingBrowserCard: () => <div data-testid="wellbeing-browser" />,
}));
vi.mock("../../components/WellbeingAndroidCard", () => ({
  WellbeingAndroidCard: () => <div data-testid="wellbeing-android" />,
}));
vi.mock("../../components/WellbeingDevicesCard", () => ({
  WellbeingDevicesCard: () => <div data-testid="wellbeing-devices" />,
}));
vi.mock("../../components/WellbeingTrackedItemsCard", () => ({
  WellbeingTrackedItemsCard: () => <div data-testid="wellbeing-tracked" />,
}));
vi.mock("../../components/WellbeingEraseCard", () => ({
  WellbeingEraseCard: () => <div data-testid="wellbeing-erase" />,
}));

const ORDER = [
  "You",
  "What Jarvis knows",
  "Coach",
  "Notifications",
  "Connections",
  "Digital wellbeing",
];

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname + loc.search}</div>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Where />
      <Routes>
        <Route path="/settings" element={<Settings />} />
        <Route path="/settings/:section" element={<Settings />} />
      </Routes>
    </MemoryRouter>,
  );
}

function stubMobile(matches: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

afterEach(() => vi.unstubAllGlobals());

describe("Settings page", () => {
  it("shows a rail of six sections in order, with state lines", () => {
    renderAt("/settings");
    const nav = screen.getByRole("navigation", { name: "Settings sections" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((l) => l.textContent?.slice(0, 20))).toEqual(
      ORDER.map((label) => expect.stringContaining(label.slice(0, 20))),
    );
    expect(links[0]).toHaveTextContent("Not set up");
    expect(links[1]).toHaveTextContent("3 things · Learning on");
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/settings/you",
      "/settings/memory",
      "/settings/coach",
      "/settings/notifications",
      "/settings/connections",
      "/settings/wellbeing",
    ]);
  });

  it("opens You at /settings and shows one section at a time", () => {
    renderAt("/settings");
    const section = screen.getByRole("region", { name: "You" });
    expect(within(section).getByTestId("profile-form")).toBeInTheDocument();
    expect(screen.queryByTestId("memory-panel")).toBeNull();
    expect(screen.getByRole("link", { name: /^You/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("opens the section named in the address", () => {
    renderAt("/settings/memory");
    const section = screen.getByRole("region", { name: "What Jarvis knows" });
    expect(within(section).getByTestId("memory-panel")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /^What Jarvis knows/ }),
    ).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: /^You/ })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("holds each section's existing panels", () => {
    const { unmount } = renderAt("/settings/coach");
    expect(screen.getByTestId("consent-panel")).toBeInTheDocument();
    expect(screen.getByTestId("coach-methods-panel")).toBeInTheDocument();
    unmount();

    const second = renderAt("/settings/connections");
    for (const id of [
      "gcal-panel",
      "wellbeing-browser",
      "wellbeing-android",
      "wellbeing-devices",
    ]) {
      expect(screen.getByTestId(id)).toBeInTheDocument();
    }
    second.unmount();

    const third = renderAt("/settings/wellbeing");
    expect(screen.getByTestId("wellbeing-tracked")).toBeInTheDocument();
    expect(screen.getByTestId("wellbeing-erase")).toBeInTheDocument();
    third.unmount();

    renderAt("/settings/notifications");
    expect(screen.getByTestId("notifications-panel")).toBeInTheDocument();
  });

  it("picking a rail entry changes the address and the section", () => {
    renderAt("/settings");
    fireEvent.click(screen.getByRole("link", { name: /^Coach/ }));
    expect(screen.getByTestId("where")).toHaveTextContent("/settings/coach");
    expect(screen.getByTestId("coach-methods-panel")).toBeInTheDocument();
  });

  it("redirects an unknown section to You", () => {
    renderAt("/settings/nope");
    expect(screen.getByTestId("where")).toHaveTextContent("/settings/you");
    expect(screen.getByTestId("profile-form")).toBeInTheDocument();
  });

  it("opens Connections for the Google return and keeps the query", () => {
    renderAt("/settings?gcal=connected");
    expect(screen.getByTestId("where")).toHaveTextContent(
      "/settings/connections?gcal=connected",
    );
    expect(screen.getByTestId("gcal-panel")).toBeInTheDocument();
    expect(screen.getByTestId("oauth-toast")).toBeInTheDocument();
  });

  it("lists the sections on a phone, then opens one with a way back", () => {
    stubMobile(true);
    renderAt("/settings");
    expect(screen.getByRole("link", { name: /^Coach/ })).toBeInTheDocument();
    expect(screen.queryByTestId("profile-form")).toBeNull();

    fireEvent.click(screen.getByRole("link", { name: /^What Jarvis knows/ }));
    expect(screen.getByTestId("memory-panel")).toBeInTheDocument();
    expect(
      screen.queryByRole("navigation", { name: "Settings sections" }),
    ).toBeNull();

    fireEvent.click(screen.getByRole("link", { name: "All settings" }));
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/settings$/);
    expect(
      screen.getByRole("navigation", { name: "Settings sections" }),
    ).toBeInTheDocument();
  });

  it("keeps the OAuth callback toast mounted", () => {
    renderAt("/settings");
    expect(screen.getByTestId("oauth-toast")).toBeInTheDocument();
  });
});
