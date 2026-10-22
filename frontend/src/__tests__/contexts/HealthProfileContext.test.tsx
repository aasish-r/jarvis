import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

const { listProfilesMock } = vi.hoisted(() => ({ listProfilesMock: vi.fn() }));

vi.mock("../../api/health", () => ({ listHealthProfiles: listProfilesMock }));

import {
  HealthProfileProvider,
  useHealthProfile,
} from "../../contexts/HealthProfileContext";

function SelectedProfile() {
  const {
    canAdd,
    canManageBriefs,
    canManageRecords,
    canViewPeriod,
    profile,
    setProfileUserId,
  } = useHealthProfile();
  return (
    <>
      <p>{profile ? `${profile.name}’s health` : "Loading"}</p>
      <p data-testid="permissions">{`${canAdd}/${canManageRecords}/${canManageBriefs}`}</p>
      <p data-testid="period-permissions">{String(canViewPeriod)}</p>
      <button type="button" onClick={() => setProfileUserId("owner-2")}>
        Select Maya
      </button>
    </>
  );
}

function Location() {
  return <p data-testid="location">{useLocation().search}</p>;
}

function renderProfileProvider(entry: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <HealthProfileProvider>
        <SelectedProfile />
        <Location />
      </HealthProfileProvider>
    </MemoryRouter>,
  );
}

describe("HealthProfileContext", () => {
  it("keeps the selected shared owner in the URL", async () => {
    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "contributor" },
    ]);

    renderProfileProvider("/health?profile=owner-2");

    expect(await screen.findByText("Maya’s health")).toBeVisible();
    expect(screen.getByTestId("location")).toHaveTextContent(
      "?profile=owner-2",
    );
  });

  it("updates the selected health profile from Physical Health", async () => {
    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "contributor" },
    ]);

    renderProfileProvider("/fitness");
    await screen.findByText("Aram’s health");
    fireEvent.click(screen.getByRole("button", { name: "Select Maya" }));

    expect(screen.getByTestId("location")).toHaveTextContent(
      "?profile=owner-2",
    );
  });

  it("exposes contributor and manager permissions from the profile API role", async () => {
    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "contributor" },
    ]);
    const view = renderProfileProvider("/health?profile=owner-2");
    await screen.findByText("Maya’s health");
    expect(screen.getByTestId("permissions")).toHaveTextContent(
      "true/false/false",
    );
    view.unmount();

    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "manager" },
    ]);
    renderProfileProvider("/health?profile=owner-2");
    await screen.findByText("Maya’s health");
    expect(screen.getByTestId("permissions")).toHaveTextContent(
      "true/true/true",
    );
  });

  it("derives period permissions only from period role", async () => {
    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner", period_role: "none" },
      {
        user_id: "owner-2",
        name: "Maya",
        role: "contributor",
        period_role: "none",
      },
    ]);
    const view = renderProfileProvider("/health?profile=owner-2");
    await screen.findByText("Maya’s health");
    expect(screen.getByTestId("period-permissions")).toHaveTextContent("false");
    view.unmount();
    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner", period_role: "none" },
      {
        user_id: "owner-2",
        name: "Maya",
        role: "viewer",
        period_role: "manager",
      },
    ]);
    renderProfileProvider("/health?profile=owner-2");
    await screen.findByText("Maya’s health");
    expect(screen.getByTestId("period-permissions")).toHaveTextContent("true");
  });
});
