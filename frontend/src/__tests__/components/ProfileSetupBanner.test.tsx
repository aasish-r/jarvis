import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ProfileSetupBanner } from "../../components/ProfileSetupBanner";

describe("ProfileSetupBanner", () => {
  it("renders a link to /settings", () => {
    render(
      <MemoryRouter>
        <ProfileSetupBanner />
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: /set up your profile/i });
    expect(link.getAttribute("href")).toBe("/settings");
  });
});
