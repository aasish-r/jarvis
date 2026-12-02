import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

const { useHealthProfileMock } = vi.hoisted(() => ({
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

import { useLocation } from "react-router-dom";
import { HealthProfileSelector } from "../../components/HealthProfileSelector";

function VisitBriefProbe() {
  const { search } = useLocation();
  return <h1>Visit brief {search}</h1>;
}

function renderPill() {
  return render(
    <MemoryRouter initialEntries={["/health"]}>
      <Routes>
        <Route path="/health" element={<HealthProfileSelector />} />
        <Route path="/health/access" element={<h1>Sharing page</h1>} />
        <Route path="/health/visit-brief" element={<VisitBriefProbe />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("HealthProfileSelector", () => {
  it("names the shared record and switches between records", () => {
    const setProfileUserId = vi.fn();
    const profiles = [
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "contributor" },
    ];
    useHealthProfileMock.mockReturnValue({
      profiles,
      profileUserId: "owner-2",
      profile: profiles[1],
      setProfileUserId,
    });

    renderPill();

    const pill = screen.getByRole("button", { name: "Health profile" });
    expect(pill).toHaveTextContent("Maya’s health");
    fireEvent.click(pill);
    fireEvent.click(screen.getByRole("menuitem", { name: "Your health" }));
    expect(setProfileUserId).toHaveBeenCalledWith("self-1");
  });

  it("reaches sharing management even with a single record", () => {
    const profiles = [{ user_id: "self-1", name: "Aram", role: "owner" }];
    useHealthProfileMock.mockReturnValue({
      profiles,
      profileUserId: "self-1",
      profile: profiles[0],
      setProfileUserId: vi.fn(),
    });

    renderPill();

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    expect(
      screen.queryByRole("menuitem", { name: "Maya’s health" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("menuitem", { name: "Sharing…" }));
    expect(screen.getByRole("heading", { name: "Sharing page" })).toBeVisible();
  });

  it("starts a visit brief for the record on show, when the viewer may manage briefs", () => {
    const profiles = [
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "manager" },
    ];
    useHealthProfileMock.mockReturnValue({
      profiles,
      profileUserId: "owner-2",
      profile: profiles[1],
      setProfileUserId: vi.fn(),
      canManageBriefs: true,
    });

    renderPill();

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    fireEvent.click(
      screen.getByRole("menuitem", { name: "Prepare a visit brief…" }),
    );
    expect(
      screen.getByRole("heading", {
        name: "Visit brief ?domain=combined&profile=owner-2",
      }),
    ).toBeVisible();
  });

  it("offers no visit brief to a viewer who may not manage briefs", () => {
    const profiles = [
      { user_id: "self-1", name: "Aram", role: "owner" },
      { user_id: "owner-2", name: "Maya", role: "viewer" },
    ];
    useHealthProfileMock.mockReturnValue({
      profiles,
      profileUserId: "owner-2",
      profile: profiles[1],
      setProfileUserId: vi.fn(),
      canManageBriefs: false,
    });

    renderPill();

    fireEvent.click(screen.getByRole("button", { name: "Health profile" }));
    expect(
      screen.queryByRole("menuitem", { name: "Prepare a visit brief…" }),
    ).not.toBeInTheDocument();
  });
});
