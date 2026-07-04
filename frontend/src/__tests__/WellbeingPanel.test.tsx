import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WellbeingPanel } from "../components/WellbeingPanel";

vi.mock("../api/wellbeing", () => ({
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
} from "../api/wellbeing";

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <WellbeingPanel />
    </QueryClientProvider>,
  );
}

describe("WellbeingPanel", () => {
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

  it("shows the section heading", async () => {
    renderPanel();
    expect(screen.getByText("Digital Wellbeing")).toBeInTheDocument();
    expect(screen.getByText("Browser Extension")).toBeInTheDocument();
  });

  it("shows native Android setup copy with legacy Automate fallback", async () => {
    renderPanel();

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

  it("generates and displays a pairing code", async () => {
    renderPanel();

    const buttons = await screen.findAllByRole("button", {
      name: /Generate pairing code/i,
    });
    fireEvent.click(buttons[0]);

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
    renderPanel();

    expect(await screen.findByText("Chrome on MacBook")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Revoke/i }));
    await waitFor(() =>
      expect(revokeDevice).toHaveBeenCalledWith("dev-1", expect.anything()),
    );
  });

  it("erases all wellbeing data after confirming", async () => {
    renderPanel();

    const eraseButton = await screen.findByRole("button", {
      name: /Erase all wellbeing data/i,
    });
    fireEvent.click(eraseButton);

    // Confirmation modal should appear
    expect(
      await screen.findByText(/Are you absolutely sure/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Erase$/ }));

    await waitFor(() => expect(wipeAllData).toHaveBeenCalledOnce());
    await waitFor(() =>
      expect(screen.getByText(/Deleted: 47 events/i)).toBeInTheDocument(),
    );
  });

  it("adds a new tracked domain", async () => {
    renderPanel();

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
});
