import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../hooks/useGCalConnection", () => ({
  useGCalConnection: vi.fn(),
}));
vi.mock("../api/gcal", () => ({
  getConnectAuthUrl: vi.fn(),
}));

import { GCalReauthBanner } from "../components/GCalReauthBanner";
import { useGCalConnection } from "../hooks/useGCalConnection";
import { getConnectAuthUrl, type GCalConnection } from "../api/gcal";

function mockStatus(status: GCalConnection["status"] | undefined) {
  if (status === undefined) {
    vi.mocked(useGCalConnection).mockReturnValue({
      data: undefined,
    } as unknown as ReturnType<typeof useGCalConnection>);
    return;
  }
  vi.mocked(useGCalConnection).mockReturnValue({
    data: {
      status,
      email: "alex@example.com",
      connected_at: "2026-05-22T10:00:00Z",
      last_pinged_at: null,
    },
  } as unknown as ReturnType<typeof useGCalConnection>);
}

describe("GCalReauthBanner", () => {
  let originalLocation: Location;

  beforeEach(() => {
    vi.mocked(useGCalConnection).mockReset();
    vi.mocked(getConnectAuthUrl)
      .mockReset()
      .mockResolvedValue("https://accounts.google.com/o/oauth2/auth?stub=1");
    originalLocation = window.location;
    // jsdom: replace location with a writable stub
    Object.defineProperty(window, "location", {
      writable: true,
      value: { href: "" } as Location,
    });
  });

  afterEach(() => {
    Object.defineProperty(window, "location", {
      writable: true,
      value: originalLocation,
    });
  });

  it("renders null when status='active'", () => {
    mockStatus("active");
    const { container } = render(<GCalReauthBanner />);
    expect(container.firstChild).toBeNull();
  });

  it("renders banner with verbatim D-20 copy when status='reauth_required'", () => {
    mockStatus("reauth_required");
    render(<GCalReauthBanner />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveAttribute("aria-live", "polite");
    expect(screen.getByText("Reconnect Google Calendar")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Your authorization expired. Jarvis isn't reading your meetings.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Reconnect" }),
    ).toBeInTheDocument();
  });

  it("Reconnect button click fetches auth URL then navigates", async () => {
    mockStatus("reauth_required");
    render(<GCalReauthBanner />);
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    await waitFor(() => {
      expect(getConnectAuthUrl).toHaveBeenCalled();
      expect(window.location.href).toBe(
        "https://accounts.google.com/o/oauth2/auth?stub=1",
      );
    });
  });

  it("variant='inline' renders p-3 instead of p-4", () => {
    mockStatus("reauth_required");
    const { container } = render(<GCalReauthBanner variant="inline" />);
    const banner = container.querySelector("[role='alert']") as HTMLElement;
    const classes = banner.className.split(/\s+/);
    expect(classes).toContain("p-3");
    expect(classes).not.toContain("p-4");
  });

  it("variant='default' renders p-4 not p-3", () => {
    mockStatus("reauth_required");
    const { container } = render(<GCalReauthBanner />);
    const banner = container.querySelector("[role='alert']") as HTMLElement;
    const classes = banner.className.split(/\s+/);
    expect(classes).toContain("p-4");
    expect(classes).not.toContain("p-3");
  });

  it("renders null when status='disconnected' or 'revoked'", () => {
    mockStatus("disconnected");
    const { container: c1 } = render(<GCalReauthBanner />);
    expect(c1.firstChild).toBeNull();

    mockStatus("revoked");
    const { container: c2 } = render(<GCalReauthBanner />);
    expect(c2.firstChild).toBeNull();
  });
});
