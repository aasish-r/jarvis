import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../hooks/useGCalConnection", () => ({
  useGCalConnection: vi.fn(),
}));
vi.mock("../hooks/useGCalCalendars", () => ({
  useGCalCalendars: vi.fn(),
}));
vi.mock("../api/gcal", () => ({
  saveCalendarSelection: vi.fn(),
  disconnectGCal: vi.fn(),
  getConnectAuthUrl: vi.fn(),
}));

import { useGCalConnection } from "../hooks/useGCalConnection";
import { useGCalCalendars } from "../hooks/useGCalCalendars";
import {
  disconnectGCal,
  getConnectAuthUrl,
  saveCalendarSelection,
  type GCalCalendar,
  type GCalConnection,
} from "../api/gcal";
import { GoogleCalendarPanel } from "../components/GoogleCalendarPanel";
import { OAuthCallbackToast } from "../components/OAuthCallbackToast";
import { ToastProvider } from "../ui";

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return {
    qc,
    ...render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <GoogleCalendarPanel />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}

function mockConnection(data: GCalConnection | undefined, isLoading = false) {
  vi.mocked(useGCalConnection).mockReturnValue({
    data,
    isLoading,
  } as unknown as ReturnType<typeof useGCalConnection>);
}

function mockCalendars(data: GCalCalendar[] | undefined, isLoading = false) {
  vi.mocked(useGCalCalendars).mockReturnValue({
    data,
    isLoading,
  } as unknown as ReturnType<typeof useGCalCalendars>);
}

describe("GoogleCalendarPanel", () => {
  let originalLocation: Location;

  beforeEach(() => {
    vi.mocked(useGCalConnection).mockReset();
    vi.mocked(useGCalCalendars).mockReset();
    vi.mocked(saveCalendarSelection).mockReset().mockResolvedValue(undefined);
    vi.mocked(disconnectGCal).mockReset().mockResolvedValue(undefined);
    vi.mocked(getConnectAuthUrl)
      .mockReset()
      .mockResolvedValue("https://accounts.google.com/o/oauth2/auth?stub=1");
    originalLocation = window.location;
    Object.defineProperty(window, "location", {
      writable: true,
      value: { href: "" } as Location,
    });
    mockCalendars(undefined);
  });

  afterEach(() => {
    Object.defineProperty(window, "location", {
      writable: true,
      value: originalLocation,
    });
  });

  it("Test 1: disconnected state shows description + Connect Google Calendar button", async () => {
    mockConnection({
      status: "disconnected",
      email: null,
      connected_at: null,
      last_pinged_at: null,
    });
    renderPanel();
    expect(screen.getByText("Google Calendar")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Connect your Google account so Jarvis can read your meetings and schedule around them\. Read-only access — Jarvis never writes to your calendar\./,
      ),
    ).toBeInTheDocument();
    const btn = screen.getByRole("button", { name: "Connect Google Calendar" });
    fireEvent.click(btn);
    await waitFor(() => {
      expect(getConnectAuthUrl).toHaveBeenCalled();
      expect(window.location.href).toBe(
        "https://accounts.google.com/o/oauth2/auth?stub=1",
      );
    });
  });

  it("Test 2: connected state shows email, calendar list with selected flags, Save disabled, Disconnect enabled", async () => {
    mockConnection({
      status: "active",
      email: "alex@example.com",
      connected_at: new Date(Date.now() - 5 * 60_000).toISOString(),
      last_pinged_at: null,
    });
    mockCalendars([
      {
        id: "primary",
        summary: "alex@example.com",
        access_role: "owner",
        is_primary: true,
        background_color: "#0d3691",
        selected: true,
      },
      {
        id: "work",
        summary: "Work",
        access_role: "writer",
        is_primary: false,
        background_color: "#cc4747",
        selected: true,
      },
      {
        id: "holidays",
        summary: "Holidays in India",
        access_role: "reader",
        is_primary: false,
        background_color: "#2ecc71",
        selected: false,
      },
    ]);
    renderPanel();
    // Connected header shows the email prominently
    expect(
      screen.getAllByText("alex@example.com").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Connected as/)).toBeInTheDocument();
    expect(screen.getByText("Your calendars")).toBeInTheDocument();
    expect(screen.getByLabelText("Toggle calendar Work")).toBeChecked();
    expect(
      screen.getByLabelText("Toggle calendar Holidays in India"),
    ).not.toBeChecked();
    // role tags rendered for non-primary
    expect(screen.getByText("Writer")).toBeInTheDocument();
    expect(screen.getByText("Reader")).toBeInTheDocument();
    const saveBtn = screen.getByRole("button", { name: "Save" });
    expect(saveBtn).toBeDisabled();
    const disconnectBtn = screen.getByRole("button", {
      name: "Disconnect Google Calendar",
    });
    expect(disconnectBtn).toBeEnabled();
  });

  it("Test 3: toggling pendingSelections enables Save; toggling back disables it", async () => {
    mockConnection({
      status: "active",
      email: "alex@example.com",
      connected_at: new Date().toISOString(),
      last_pinged_at: null,
    });
    mockCalendars([
      {
        id: "primary",
        summary: "alex@example.com",
        access_role: "owner",
        is_primary: true,
        background_color: null,
        selected: true,
      },
      {
        id: "holidays",
        summary: "Holidays",
        access_role: "reader",
        is_primary: false,
        background_color: null,
        selected: false,
      },
    ]);
    renderPanel();
    const cb = screen.getByLabelText("Toggle calendar Holidays");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.click(cb);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Save" })).toBeEnabled(),
    );
    fireEvent.click(cb);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Save" })).toBeDisabled(),
    );
  });

  it("Test 4: save mutation calls saveCalendarSelection with selected ids and invalidates ['gcal']", async () => {
    mockConnection({
      status: "active",
      email: "alex@example.com",
      connected_at: new Date().toISOString(),
      last_pinged_at: null,
    });
    mockCalendars([
      {
        id: "primary",
        summary: "alex@example.com",
        access_role: "owner",
        is_primary: true,
        background_color: null,
        selected: true,
      },
      {
        id: "work",
        summary: "Work",
        access_role: "writer",
        is_primary: false,
        background_color: null,
        selected: false,
      },
    ]);
    const { qc } = renderPanel();
    const invalidateSpy = vi.spyOn(qc, "invalidateQueries");
    fireEvent.click(screen.getByLabelText("Toggle calendar Work"));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Save" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(saveCalendarSelection).toHaveBeenCalledTimes(1);
    });
    const calledWith = vi.mocked(saveCalendarSelection).mock.calls[0][0];
    expect(calledWith).toContain("primary");
    expect(calledWith).toContain("work");
    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["gcal"] });
    });
    expect(
      await screen.findByText("Calendar selection saved."),
    ).toBeInTheDocument();
  });

  it("Test 5: disconnect mutation calls disconnectGCal and invalidates ['gcal']", async () => {
    mockConnection({
      status: "active",
      email: "alex@example.com",
      connected_at: new Date().toISOString(),
      last_pinged_at: null,
    });
    mockCalendars([]);
    const { qc } = renderPanel();
    const invalidateSpy = vi.spyOn(qc, "invalidateQueries");
    fireEvent.click(
      screen.getByRole("button", { name: "Disconnect Google Calendar" }),
    );
    await waitFor(() => expect(disconnectGCal).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["gcal"] }),
    );
    expect(
      await screen.findByText(/Disconnected from Google\./),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Reconnect" }),
    ).toBeInTheDocument();
  });

  it("Test 6: reauth_required state renders inline banner + dimmed list + disabled Save", () => {
    mockConnection({
      status: "reauth_required",
      email: "alex@example.com",
      connected_at: new Date().toISOString(),
      last_pinged_at: null,
    });
    mockCalendars([
      {
        id: "primary",
        summary: "alex@example.com",
        access_role: "owner",
        is_primary: true,
        background_color: null,
        selected: true,
      },
    ]);
    const { container } = renderPanel();
    // Inline banner present (alert role)
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("Reconnect Google Calendar")).toBeInTheDocument();
    // Calendar list dimmed via opacity-60 wrapper
    const dimmed = container.querySelector(".opacity-60.pointer-events-none");
    expect(dimmed).not.toBeNull();
    // Save disabled
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("Test 7: while connection is loading, panel renders Loading… and no Connect button", () => {
    mockConnection(undefined, true);
    renderPanel();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Connect Google Calendar" }),
    ).toBeNull();
  });
});

describe("OAuthCallbackToast", () => {
  function renderToast(initialEntry: string) {
    return render(
      <MemoryRouter initialEntries={[initialEntry]}>
        <ToastProvider>
          <OAuthCallbackToast />
        </ToastProvider>
      </MemoryRouter>,
    );
  }

  it("Test 8: ?gcal=connected renders success toast", () => {
    renderToast("/settings?gcal=connected");
    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(
      screen.getByText("Connected to Google Calendar."),
    ).toBeInTheDocument();
  });

  it("Test 9: error reason mapping covers the 4 documented cases + fallback", () => {
    const cases: Array<[string, string]> = [
      [
        "/settings?gcal=error&reason=invalid_state",
        "Connection request expired. Please try again.",
      ],
      [
        "/settings?gcal=error&reason=user_cancelled",
        "Connect cancelled. You can try again any time.",
      ],
      [
        "/settings?gcal=error&reason=exchange_failed",
        "Couldn't connect to Google. Please try again.",
      ],
      ["/settings?gcal=error", "Couldn't connect to Google. Please try again."],
    ];
    for (const [url, expected] of cases) {
      const { unmount } = renderToast(url);
      const alert = screen.getByRole("alert");
      expect(alert).toHaveAttribute("aria-live", "assertive");
      expect(screen.getByText(expected)).toBeInTheDocument();
      unmount();
    }
  });
});
