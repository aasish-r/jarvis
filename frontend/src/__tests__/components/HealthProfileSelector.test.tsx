import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { useHealthProfileMock } = vi.hoisted(() => ({
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

import { HealthProfileSelector } from "../../components/HealthProfileSelector";

describe("HealthProfileSelector", () => {
  it("names accessible shared owners and selects their profile", () => {
    const setProfileUserId = vi.fn();
    useHealthProfileMock.mockReturnValue({
      profiles: [
        { user_id: "self-1", name: "Aram", role: "owner" },
        { user_id: "owner-2", name: "Maya", role: "contributor" },
      ],
      profileUserId: "owner-2",
      setProfileUserId,
    });

    render(<HealthProfileSelector />);

    expect(
      (
        screen.getByRole("option", {
          name: "Maya’s health",
        }) as HTMLOptionElement
      ).selected,
    ).toBe(true);
    fireEvent.change(screen.getByLabelText("Health profile"), {
      target: { value: "self-1" },
    });
    expect(setProfileUserId).toHaveBeenCalledWith("self-1");
  });
});
