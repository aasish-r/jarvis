import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WellbeingAndroidCard } from "../../components/WellbeingAndroidCard";
import { WellbeingBrowserCard } from "../../components/WellbeingBrowserCard";
import { WellbeingDevicesCard } from "../../components/WellbeingDevicesCard";
import { WellbeingEraseCard } from "../../components/WellbeingEraseCard";
import { WellbeingTrackedItemsCard } from "../../components/WellbeingTrackedItemsCard";

vi.mock("../../api/wellbeing", () => ({
  generateLinkCode: vi.fn(),
  listDevices: vi.fn(),
  revokeDevice: vi.fn(),
  listDomains: vi.fn(),
  upsertDomain: vi.fn(),
  deleteDomain: vi.fn(),
  wipeAllData: vi.fn(),
}));

import {
  deleteDomain,
  generateLinkCode,
  listDevices,
  listDomains,
  revokeDevice,
  upsertDomain,
  wipeAllData,
} from "../../api/wellbeing";

// The five cards render side by side on the Settings page, in this order.
function renderCards() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <WellbeingBrowserCard />
      <WellbeingAndroidCard />
      <WellbeingDevicesCard />
      <WellbeingTrackedItemsCard />
      <WellbeingEraseCard />
    </QueryClientProvider>,
  );
}

describe("Wellbeing cards", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listDevices).mockResolvedValue([]);
    vi.mocked(listDomains).mockResolvedValue([]);
    vi.mocked(revokeDevice).mockResolvedValue(undefined);
    vi.mocked(deleteDomain).mockResolvedValue(undefined);
    vi.mocked(generateLinkCode).mockResolvedValue({
      code: "F7K3M9",
      expires_at: new Date(Date.now() + 600_000).toISOString(),
    });
    vi.mocked(upsertDomain).mockImplementation(async (d) => ({
      domain: d.domain ?? null,
      kind: d.kind ?? "web",
      app_package: d.app_package ?? null,
      category: d.category ?? "other",
      enabled: d.enabled ?? true,
      capture_titles: d.capture_titles ?? true,
    }));
    vi.mocked(wipeAllData).mockResolvedValue({
      deleted: {
        events: 47,
        rollups: 12,
        tracked_domains: 5,
        link_tokens: 1,
        devices: 1,
      },
    });
  });

  it("renders one heading per concern card", () => {
    renderCards();

    expect(
      screen.getByRole("heading", { name: "Browser extension" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Android phone" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Linked devices" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Tracked items" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Erase all data" }),
    ).toBeInTheDocument();
  });

  it("shows native Android setup copy with legacy Automate fallback", async () => {
    renderCards();

    expect(screen.getByText(/native Jarvis app/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Usage Access before syncing/i),
    ).toBeInTheDocument();

    const setupLink = screen.getByRole("link", {
      name: /android-wellbeing-app README/i,
    });
    expect(setupLink).toHaveAttribute(
      "href",
      "/static/mobile/android-wellbeing-app/README.md",
    );

    fireEvent.click(
      screen.getAllByRole("button", { name: /Generate pairing code/i })[1],
    );

    await waitFor(() => {
      expect(screen.getByText(/Legacy Automate flow/i)).toBeInTheDocument();
    });
    expect(
      screen.getByRole("link", { name: /jarvis-android-wellbeing.flo/i }),
    ).toHaveAttribute("href", "/static/mobile/jarvis-android-wellbeing.flo");
  });

  it("generates and displays a browser pairing code", async () => {
    renderCards();

    fireEvent.click(
      screen.getAllByRole("button", { name: /Generate pairing code/i })[0],
    );

    await waitFor(() => {
      expect(screen.getByText("F7K3M9")).toBeInTheDocument();
    });
    expect(generateLinkCode).toHaveBeenCalledOnce();
  });

  it("lists active devices and supports revoke", async () => {
    vi.mocked(listDevices).mockResolvedValue([
      {
        id: "dev-1",
        name: "Chrome on MacBook",
        created_at: new Date().toISOString(),
        last_seen_at: new Date().toISOString(),
        revoked_at: null,
      },
    ]);
    renderCards();

    expect(await screen.findByText("Chrome on MacBook")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Revoke/i }));
    await waitFor(() =>
      expect(revokeDevice).toHaveBeenCalledWith("dev-1", expect.anything()),
    );
  });

  it("adds a new tracked domain", async () => {
    renderCards();

    const input = await screen.findByPlaceholderText(/example.com/i);
    fireEvent.change(input, { target: { value: "Example.com" } });
    fireEvent.click(screen.getByRole("button", { name: /^Add$/ }));

    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        {
          domain: "example.com",
          kind: "web",
          category: "social",
          enabled: true,
          capture_titles: true,
        },
        expect.anything(),
      ),
    );
  });

  it("pauses tracking an item from its switch and changes its category", async () => {
    vi.mocked(listDomains).mockResolvedValue([
      {
        domain: "example.com",
        kind: "web",
        app_package: null,
        category: "social",
        enabled: true,
        capture_titles: true,
      },
    ]);
    renderCards();

    const trackSwitch = await screen.findByRole("switch", {
      name: "Track example.com",
    });
    expect(trackSwitch).toHaveAttribute("aria-checked", "true");
    fireEvent.click(trackSwitch);

    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        expect.objectContaining({ domain: "example.com", enabled: false }),
        expect.anything(),
      ),
    );

    fireEvent.change(
      screen.getByRole("combobox", { name: "Category for example.com" }),
      { target: { value: "news" } },
    );
    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        expect.objectContaining({ domain: "example.com", category: "news" }),
        expect.anything(),
      ),
    );
  });

  it("switches the pause off per item and marks an item as work", async () => {
    vi.mocked(listDomains).mockResolvedValue([
      {
        domain: "example.com",
        kind: "web",
        app_package: null,
        category: "social",
        enabled: true,
        capture_titles: true,
        pause_enabled: true,
      },
      {
        domain: null,
        kind: "android",
        app_package: "com.slack",
        category: "professional",
        enabled: true,
        capture_titles: false,
        pause_enabled: true,
      },
    ]);
    renderCards();

    const pause = await screen.findByRole("switch", {
      name: "Pause during focus for example.com",
    });
    expect(pause).toHaveAttribute("aria-checked", "true");
    fireEvent.click(pause);
    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        expect.objectContaining({
          domain: "example.com",
          pause_enabled: false,
        }),
        expect.anything(),
      ),
    );

    fireEvent.click(
      screen.getByRole("switch", { name: "Used for work: example.com" }),
    );
    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        expect.objectContaining({
          domain: "example.com",
          category: "professional",
        }),
        expect.anything(),
      ),
    );

    // A work app shows the pause off and locked, with the hint.
    const slackPause = screen.getByRole("switch", {
      name: "Pause during focus for com.slack",
    });
    expect(slackPause).toHaveAttribute("aria-checked", "false");
    expect(slackPause).toBeDisabled();
    expect(screen.getByText("Work apps never pause.")).toBeInTheDocument();

    // Switching work off restores a non-work category.
    fireEvent.click(
      screen.getByRole("switch", { name: "Used for work: com.slack" }),
    );
    await waitFor(() =>
      expect(upsertDomain).toHaveBeenCalledWith(
        expect.objectContaining({
          app_package: "com.slack",
          category: "other",
        }),
        expect.anything(),
      ),
    );
  });

  it("removes a tracked item", async () => {
    vi.mocked(listDomains).mockResolvedValue([
      {
        domain: "example.com",
        kind: "web",
        app_package: null,
        category: "social",
        enabled: true,
        capture_titles: true,
      },
    ]);
    renderCards();

    fireEvent.click(
      await screen.findByRole("button", { name: "Remove example.com" }),
    );
    await waitFor(() =>
      expect(deleteDomain).toHaveBeenCalledWith(
        "example.com",
        expect.anything(),
      ),
    );
  });

  it("erases all wellbeing data after confirming", async () => {
    renderCards();

    fireEvent.click(
      await screen.findByRole("button", { name: /Erase all wellbeing data/i }),
    );

    expect(
      await screen.findByText(/Are you absolutely sure/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Erase$/ }));

    await waitFor(() => expect(wipeAllData).toHaveBeenCalledOnce());
    await waitFor(() =>
      expect(screen.getByText(/Deleted: 47 events/i)).toBeInTheDocument(),
    );
  });
});
