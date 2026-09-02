import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatLocalDate, todayLocalIso } from "../../lib/dates";

const { getBleedDays, putBleedDay, deleteBleedDay, getCycleContext, startCycle, endCycle, deleteCycle, useHealthProfileMock } = vi.hoisted(() => ({
  getBleedDays: vi.fn(), putBleedDay: vi.fn(), deleteBleedDay: vi.fn(), getCycleContext: vi.fn(), startCycle: vi.fn(), endCycle: vi.fn(), deleteCycle: vi.fn(), useHealthProfileMock: vi.fn(),
}));
vi.mock("../../api/health", () => ({ getBleedDays, putBleedDay, deleteBleedDay, getCycleContext, startCycle, endCycle, deleteCycle, createHealthOccurrence: vi.fn() }));
vi.mock("../../contexts/HealthProfileContext", () => ({ useHealthProfile: useHealthProfileMock }));
import { PeriodTab } from "../../components/PeriodTab";

function renderTab() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PeriodTab /></QueryClientProvider>);
}

describe("PeriodTab", () => {
  beforeEach(() => {
    useHealthProfileMock.mockReturnValue({ profile: { user_id: "self-1", name: "Aram", role: "owner" }, canAdd: true, canViewPeriod: true, canAddPeriod: true, canManagePeriod: true });
    getBleedDays.mockResolvedValue([]);
    getCycleContext.mockResolvedValue({ confidence: "building", label: null, estimated_next_start: null, cycles: [] });
    putBleedDay.mockResolvedValue({});
    deleteBleedDay.mockResolvedValue(undefined);
  });
  afterEach(() => vi.clearAllMocks());

  it("shows every day in the current month and locks future days", async () => {
    renderTab();
    const today = new Date(`${todayLocalIso()}T12:00:00`);
    const monthStart = new Date(today.getFullYear(), today.getMonth(), 1);
    const monthEnd = new Date(today.getFullYear(), today.getMonth() + 1, 0);
    const label = (date: Date) => date.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
    const tomorrow = new Date(today);
    tomorrow.setDate(today.getDate() + 1);

    expect(await screen.findByRole("grid", { name: "Period calendar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: label(monthStart) })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: label(monthEnd) })).toBeInTheDocument();
    if (tomorrow.getMonth() === today.getMonth()) expect(screen.getByRole("button", { name: label(tomorrow) })).toBeDisabled();
  });

  it("saves and replaces a past day's flow, then deletes it for No bleeding", async () => {
    renderTab();
    const past = new Date(`${todayLocalIso()}T12:00:00`);
    past.setDate(past.getDate() - 7);
    const pastDate = formatLocalDate(past);
    if (past.getMonth() !== new Date(`${todayLocalIso()}T12:00:00`).getMonth()) {
      fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    }
    fireEvent.click(screen.getByRole("button", { name: past.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }) }));
    fireEvent.click(screen.getByRole("button", { name: "Spotting" }));
    await waitFor(() => expect(putBleedDay).toHaveBeenCalledWith(pastDate, { date: pastDate, flow: "spotting", note: null }, "self-1"));
    fireEvent.click(screen.getByRole("button", { name: "Heavy" }));
    await waitFor(() => expect(putBleedDay).toHaveBeenLastCalledWith(pastDate, { date: pastDate, flow: "heavy", note: null }, "self-1"));
    fireEvent.click(screen.getByRole("button", { name: "No bleeding" }));
    await waitFor(() => expect(deleteBleedDay).toHaveBeenCalled());
    expect(deleteBleedDay.mock.calls[0]?.[0]).toBe(pastDate);
  });

  it("saves notes and preserves them for retry after a failed request", async () => {
    putBleedDay.mockRejectedValueOnce(new Error("offline"));
    renderTab();
    const today = new Date(`${todayLocalIso()}T12:00:00`);
    fireEvent.click(screen.getByRole("button", { name: today.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }) }));
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "Cramps" } });
    fireEvent.click(screen.getByRole("button", { name: "Light" }));
    await waitFor(() => expect(screen.getByText(/could not save/i)).toBeInTheDocument());
    expect(screen.getByLabelText("Note")).toHaveValue("Cramps");
    fireEvent.click(screen.getByRole("button", { name: "Light" }));
    await waitFor(() => expect(putBleedDay).toHaveBeenLastCalledWith(todayLocalIso(), { date: todayLocalIso(), flow: "light", note: "Cramps" }, "self-1"));
  });

  it("preserves a shared draft after access changes", async () => {
    useHealthProfileMock.mockReturnValue({ profile: { user_id: "owner-2", name: "Maya", role: "contributor" }, canAdd: true, canViewPeriod: true, canAddPeriod: true, canManagePeriod: false });
    putBleedDay.mockRejectedValueOnce({ response: { status: 404 } });
    renderTab();
    fireEvent.click(screen.getByRole("button", { name: new Date(`${todayLocalIso()}T12:00:00`).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }) }));
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "Shared draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Light" }));
    await waitFor(() => expect(screen.getByText("Access changed. Choose another profile.")).toBeInTheDocument());
    expect(screen.getByLabelText("Note")).toHaveValue("Shared draft");
    expect(putBleedDay).toHaveBeenCalledWith(todayLocalIso(), expect.any(Object), "owner-2");
  });
});
