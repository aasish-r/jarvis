// @vitest-environment jsdom
// happy-dom enforces number-input step validation strictly; `height_cm`'s
// step="0.1" makes 178 a step mismatch there, so implicit submit never fires.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

const getProfile = vi.fn();
const putProfile = vi.fn();

vi.mock("../../api/profile", () => ({
  getProfile: (...args: unknown[]) => getProfile(...args),
  putProfile: (...args: unknown[]) => putProfile(...args),
}));

import { ProfileForm } from "../../components/ProfileForm";

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

describe("ProfileForm", () => {
  it("submits filled-in fields and shows saved confirmation", async () => {
    getProfile.mockResolvedValue({
      user_id: "u1",
      sex_at_birth: null,
      birth_year: null,
      height_cm: null,
      primary_goal_id: null,
      weekly_cheat_meals_limit: 2,
      weekly_cheat_workouts_limit: 1,
      is_complete: false,
    });
    putProfile.mockResolvedValue({
      user_id: "u1",
      sex_at_birth: "male",
      birth_year: 1992,
      height_cm: 178,
      primary_goal_id: null,
      weekly_cheat_meals_limit: 2,
      weekly_cheat_workouts_limit: 1,
      is_complete: true,
    });

    render(wrap(<ProfileForm />));
    await screen.findByLabelText(/sex at birth/i);

    fireEvent.change(screen.getByLabelText(/sex at birth/i), {
      target: { value: "male" },
    });
    fireEvent.change(screen.getByLabelText(/birth year/i), {
      target: { value: "1992" },
    });
    fireEvent.change(screen.getByLabelText(/height \(cm\)/i), {
      target: { value: "178" },
    });

    fireEvent.click(screen.getByRole("button", { name: /save profile/i }));

    await waitFor(() => expect(putProfile).toHaveBeenCalledTimes(1));
    expect(putProfile).toHaveBeenCalledWith({
      sex_at_birth: "male",
      birth_year: 1992,
      height_cm: 178,
    });
    expect(await screen.findByText(/^saved$/i)).toBeInTheDocument();
  });

  it("prefills existing profile values", async () => {
    getProfile.mockResolvedValue({
      user_id: "u1",
      sex_at_birth: "female",
      birth_year: 1990,
      height_cm: 165,
      primary_goal_id: null,
      weekly_cheat_meals_limit: 2,
      weekly_cheat_workouts_limit: 1,
      is_complete: true,
    });

    render(wrap(<ProfileForm />));

    await waitFor(() =>
      expect(
        (screen.getByLabelText(/birth year/i) as HTMLInputElement).value,
      ).toBe("1990"),
    );
    expect(
      (screen.getByLabelText(/height \(cm\)/i) as HTMLInputElement).value,
    ).toBe("165");
    expect(
      (screen.getByLabelText(/sex at birth/i) as HTMLSelectElement).value,
    ).toBe("female");
  });
});
