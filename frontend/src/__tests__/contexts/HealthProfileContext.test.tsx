import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

const { listProfilesMock } = vi.hoisted(() => ({ listProfilesMock: vi.fn() }));

vi.mock("../../api/health", () => ({ listHealthProfiles: listProfilesMock }));

import {
  HealthProfileProvider,
  useHealthProfile,
} from "../../contexts/HealthProfileContext";

function SelectedProfile() {
  const { canAdd, canManageBriefs, canManageRecords, profile } = useHealthProfile();
  return <><p>{profile ? `${profile.name}’s health` : "Loading"}</p><p data-testid="permissions">{`${canAdd}/${canManageRecords}/${canManageBriefs}`}</p></>;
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

  it("exposes contributor and manager permissions from the profile API role", async () => {
    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "contributor" },
    ]);
    const view = renderProfileProvider("/health?profile=owner-2");
    await screen.findByText("Maya’s health");
    expect(screen.getByTestId("permissions")).toHaveTextContent("true/false/false");
    view.unmount();

    listProfilesMock.mockResolvedValue([
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "manager" },
    ]);
    renderProfileProvider("/health?profile=owner-2");
    await screen.findByText("Maya’s health");
    expect(screen.getByTestId("permissions")).toHaveTextContent("true/true/true");
  });
});
