import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CaptureCard } from "../../components/finance/CaptureCard";
import type {
  FinanceMailConnection,
  FinanceReviewCandidate,
} from "../../types/finance";

function connection(
  overrides: Partial<FinanceMailConnection> = {},
): FinanceMailConnection {
  return {
    status: "disconnected",
    email: null,
    label: "Jarvis/Finance",
    last_synced_at: null,
    last_error: null,
    setup_hint:
      "Connect Gmail to capture transaction alerts. Jarvis reads only the 'Jarvis/Finance' label with read-only access.",
    ...overrides,
  };
}

function renderCard(overrides: {
  connection?: FinanceMailConnection;
  candidates?: FinanceReviewCandidate[];
  loading?: boolean;
  error?: boolean;
  notice?: string | null;
  onConnect?: () => void;
  onDisconnect?: () => void;
  onRetry?: () => void;
}) {
  return render(
    <CaptureCard
      connection={overrides.connection}
      candidates={overrides.candidates ?? []}
      loading={overrides.loading}
      error={overrides.error}
      notice={overrides.notice}
      onConnect={overrides.onConnect ?? vi.fn()}
      onDisconnect={overrides.onDisconnect ?? vi.fn()}
      onRetry={overrides.onRetry ?? vi.fn()}
    />,
  );
}

describe("CaptureCard", () => {
  it("offers Connect when Gmail is not connected", () => {
    const onConnect = vi.fn();
    renderCard({ connection: connection(), onConnect });

    expect(screen.getByText(/reads only the/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Connect Gmail" }));
    expect(onConnect).toHaveBeenCalled();
  });

  it("shows email, label and last sync when connected", () => {
    const onDisconnect = vi.fn();
    renderCard({
      connection: connection({
        status: "active",
        email: "aasish@example.com",
        last_synced_at: new Date(Date.now() - 3_600_000).toISOString(),
        setup_hint: null,
      }),
      candidates: [{ id: "c1" } as FinanceReviewCandidate],
      onDisconnect,
    });

    expect(screen.getByText("aasish@example.com")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(
      screen.getByText(/Label Jarvis\/Finance · last sync/),
    ).toBeInTheDocument();
    expect(screen.getByText(/last sync 1h ago/)).toBeInTheDocument();
    expect(screen.getByText("1 staged in Review")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
    expect(onDisconnect).toHaveBeenCalled();
  });

  it("surfaces the backend setup hint and a sync error quietly", () => {
    renderCard({
      connection: connection({
        status: "active",
        email: "aasish@example.com",
        setup_hint: "Create a Gmail filter that applies the label.",
        last_error: "Gmail label Jarvis/Finance not found.",
      }),
    });

    expect(
      screen.getByText("Create a Gmail filter that applies the label."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Last sync needs a look: Gmail label/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Nothing staged from Gmail right now."),
    ).toBeInTheDocument();
  });

  it("asks for a reconnect when the grant needs reauth", () => {
    const onConnect = vi.fn();
    renderCard({
      connection: connection({ status: "reauth_required" }),
      onConnect,
    });

    expect(screen.getByText(/needs to be reconnected/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reconnect Gmail" }));
    expect(onConnect).toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Disconnect" }),
    ).toBeInTheDocument();
  });

  it("shows a quiet loading state", () => {
    renderCard({ loading: true });
    expect(
      screen.getByText("Checking the Gmail connection…"),
    ).toBeInTheDocument();
  });

  it("shows an explicit error with a retry", () => {
    const onRetry = vi.fn();
    renderCard({ error: true, onRetry });

    expect(
      screen.getByText("Gmail connection didn't load."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("acknowledges the OAuth callback marker when present", () => {
    renderCard({
      connection: connection(),
      notice: "Gmail connected. The next sync will pick up labelled alerts.",
    });
    expect(
      screen.getByText(
        "Gmail connected. The next sync will pick up labelled alerts.",
      ),
    ).toBeInTheDocument();
  });

  it("never pretends to know the phone's state", () => {
    renderCard({ connection: connection() });
    expect(
      screen.getByText(/This page can't see whether your phone is paired\./),
    ).toBeInTheDocument();
    expect(screen.queryByText("Connected")).toBeNull();
  });
});
