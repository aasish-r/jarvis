import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import Settings from "../../pages/Settings";

// The page is a pure composition: each panel is mocked so this suite pins the
// page's own structure — heading, section index, and which card sits in which
// section — without data-mocking soup.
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

const SECTION_IDS = [
  "profile",
  "coaching",
  "notifications",
  "connections",
  "wellbeing",
  "memory",
] as const;

function sectionById(id: string): HTMLElement {
  const el = document.getElementById(id);
  if (!el) throw new Error(`missing section #${id}`);
  return el;
}

describe("Settings page", () => {
  it("renders the page heading", () => {
    const { container } = render(<Settings />);

    expect(
      screen.getByRole("heading", { name: "Settings" }),
    ).toBeInTheDocument();
    // The OAuth callback toast stays mounted on the page.
    expect(container).not.toBeNull();
  });

  it("renders a section index with one link per section, in order", () => {
    render(<Settings />);

    const nav = screen.getByRole("navigation", { name: "Settings sections" });
    const links = within(nav).getAllByRole("link");
    expect(links).toHaveLength(SECTION_IDS.length);

    expect(links.map((link) => link.getAttribute("href"))).toEqual(
      SECTION_IDS.map((id) => `#${id}`),
    );
    expect(links.map((link) => link.textContent)).toEqual([
      "Profile",
      "Coaching",
      "Notifications",
      "Connections",
      "Digital wellbeing",
      "Memory",
    ]);
  });

  it("marks no section current while scroll tracking is unavailable", () => {
    // happy-dom has an IntersectionObserver but no layout; without real
    // rects the highlight cannot be computed, so no pill is marked at all.
    vi.stubGlobal("IntersectionObserver", undefined);
    render(<Settings />);

    const links = screen
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href")?.startsWith("#"));
    links.forEach((link) => {
      expect(link).not.toHaveAttribute("aria-current");
    });
    vi.unstubAllGlobals();
  });

  it("resolves every section link to a real section element", () => {
    render(<Settings />);

    const nav = screen.getByRole("navigation", { name: "Settings sections" });
    within(nav)
      .getAllByRole("link")
      .forEach((link) => {
        const id = link.getAttribute("href")?.replace(/^#/, "") ?? "";
        expect(id).not.toBe("");
        expect(document.getElementById(id)).not.toBeNull();
      });
  });

  it("places each panel in its section", () => {
    render(<Settings />);

    expect(
      within(sectionById("profile")).getByTestId("profile-form"),
    ).toBeInTheDocument();
    expect(
      within(sectionById("coaching")).getByTestId("consent-panel"),
    ).toBeInTheDocument();
    expect(
      within(sectionById("coaching")).getByTestId("coach-methods-panel"),
    ).toBeInTheDocument();
    expect(
      within(sectionById("notifications")).getByTestId("notifications-panel"),
    ).toBeInTheDocument();

    const connections = sectionById("connections");
    expect(within(connections).getByTestId("gcal-panel")).toBeInTheDocument();
    expect(
      within(connections).getByTestId("wellbeing-browser"),
    ).toBeInTheDocument();
    expect(
      within(connections).getByTestId("wellbeing-android"),
    ).toBeInTheDocument();
    expect(
      within(connections).getByTestId("wellbeing-devices"),
    ).toBeInTheDocument();

    const wellbeing = sectionById("wellbeing");
    expect(
      within(wellbeing).getByTestId("wellbeing-tracked"),
    ).toBeInTheDocument();
    expect(
      within(wellbeing).getByTestId("wellbeing-erase"),
    ).toBeInTheDocument();

    expect(
      within(sectionById("memory")).getByTestId("memory-panel"),
    ).toBeInTheDocument();
  });

  it("renders the OAuth callback toast", () => {
    render(<Settings />);

    expect(screen.getByTestId("oauth-toast")).toBeInTheDocument();
  });
});
