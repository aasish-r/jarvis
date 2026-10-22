import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { inviteMock, listAccessMock, revokeMock, updateMock } = vi.hoisted(
  () => ({
    inviteMock: vi.fn(),
    listAccessMock: vi.fn(),
    revokeMock: vi.fn(),
    updateMock: vi.fn(),
  }),
);

vi.mock("../../api/health", () => ({
  inviteHealthAccess: inviteMock,
  listHealthAccess: listAccessMock,
  revokeHealthAccess: revokeMock,
  updateHealthAccessRole: updateMock,
}));

import { HealthAccessPanel } from "../../components/HealthAccessPanel";

describe("HealthAccessPanel", () => {
  beforeEach(() => {
    listAccessMock.mockResolvedValue([
      {
        id: "grant-1",
        owner_user_id: "self-1",
        member_user_id: "member-1",
        member_name: "Maya",
        role: "viewer",
        period_role: "none",
        status: "active",
        invited_at: "2026-09-01T00:00:00Z",
        accepted_at: "2026-09-01T00:00:00Z",
        revoked_at: null,
      },
    ]);
    inviteMock.mockResolvedValue({
      id: "grant-2",
      owner_user_id: "self-1",
      member_user_id: "member-2",
      role: "contributor",
      status: "pending",
      invited_at: "2026-09-01T00:00:00Z",
      accepted_at: null,
      revoked_at: null,
    });
  });

  it("lets an owner invite a contributor and revoke them", async () => {
    render(<HealthAccessPanel />);

    await screen.findByText("Maya");
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "aram@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Access"), {
      target: { value: "contributor" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Invite" }));

    expect(await screen.findByText("Invitation sent")).toBeVisible();
    expect(inviteMock).toHaveBeenCalledWith(
      "aram@example.com",
      "contributor",
      "none",
    );
    fireEvent.click(screen.getByRole("button", { name: "Revoke Maya" }));
    expect(revokeMock).toHaveBeenCalledWith("grant-1");
  });

  it("updates period access without changing health access", async () => {
    render(<HealthAccessPanel />);
    await screen.findByText("Maya");
    fireEvent.change(screen.getByLabelText("Period access for Maya"), {
      target: { value: "viewer" },
    });
    expect(updateMock).toHaveBeenCalledWith("grant-1", "viewer", "viewer");
  });

  it("disables both grant role selects until the update refreshes", async () => {
    let resolveUpdate!: () => void;
    updateMock.mockReturnValueOnce(
      new Promise<void>((resolve) => {
        resolveUpdate = resolve;
      }),
    );
    render(<HealthAccessPanel />);
    await screen.findByText("Maya");

    const access = screen.getByLabelText("Access for Maya");
    const period = screen.getByLabelText("Period access for Maya");
    fireEvent.change(period, { target: { value: "viewer" } });
    expect(access).toBeDisabled();
    expect(period).toBeDisabled();

    resolveUpdate();
    await vi.waitFor(() => expect(access).not.toBeDisabled());
  });

  it("locks only the grant being updated", async () => {
    listAccessMock.mockResolvedValue([
      {
        id: "grant-1",
        owner_user_id: "self-1",
        member_user_id: "member-1",
        member_name: "Maya",
        role: "viewer",
        period_role: "none",
        status: "active",
        invited_at: "2026-09-01T00:00:00Z",
        accepted_at: "2026-09-01T00:00:00Z",
        revoked_at: null,
      },
      {
        id: "grant-2",
        owner_user_id: "self-1",
        member_user_id: "member-2",
        member_name: "Nina",
        role: "viewer",
        period_role: "none",
        status: "active",
        invited_at: "2026-09-01T00:00:00Z",
        accepted_at: "2026-09-01T00:00:00Z",
        revoked_at: null,
      },
    ]);
    const resolvers = new Map<string, () => void>();
    updateMock.mockImplementation(
      (id: string) =>
        new Promise<void>((resolve) => {
          resolvers.set(id, resolve);
        }),
    );
    render(<HealthAccessPanel />);
    await screen.findByText("Nina");

    fireEvent.change(screen.getByLabelText("Period access for Maya"), {
      target: { value: "viewer" },
    });
    fireEvent.change(screen.getByLabelText("Period access for Nina"), {
      target: { value: "viewer" },
    });
    expect(screen.getByLabelText("Access for Maya")).toBeDisabled();
    expect(screen.getByLabelText("Period access for Maya")).toBeDisabled();
    expect(screen.getByLabelText("Access for Nina")).toBeDisabled();
    expect(screen.getByLabelText("Period access for Nina")).toBeDisabled();

    resolvers.get("grant-1")?.();
    await vi.waitFor(() =>
      expect(screen.getByLabelText("Access for Maya")).not.toBeDisabled(),
    );
    expect(screen.getByLabelText("Access for Nina")).toBeDisabled();
    resolvers.get("grant-2")?.();
    await vi.waitFor(() =>
      expect(screen.getByLabelText("Access for Nina")).not.toBeDisabled(),
    );
  });

  it("does not show owner controls to collaborators", () => {
    render(<HealthAccessPanel isOwner={false} />);

    expect(
      screen.queryByRole("button", { name: "Invite" }),
    ).not.toBeInTheDocument();
  });
});
