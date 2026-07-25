import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { createHealthOccurrenceMock, findExactHealthIssueMock, signUploadMock, uploadFileToGcsMock, finalizeAttachmentMock } = vi.hoisted(() => ({ createHealthOccurrenceMock: vi.fn(), findExactHealthIssueMock: vi.fn(), signUploadMock: vi.fn(), uploadFileToGcsMock: vi.fn(), finalizeAttachmentMock: vi.fn() }));

vi.mock("../../api/health", () => ({
  createHealthOccurrence: createHealthOccurrenceMock,
  findExactHealthIssue: findExactHealthIssueMock,
}));
vi.mock("../../api/comments", () => ({
  signUpload: signUploadMock,
  uploadFileToGcs: uploadFileToGcsMock,
  finalizeAttachment: finalizeAttachmentMock,
}));

import { HealthQuickLog } from "../../components/HealthQuickLog";

describe("HealthQuickLog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    findExactHealthIssueMock.mockResolvedValue([]);
    createHealthOccurrenceMock.mockResolvedValue({});
  });

  it("shows the domain prompt, visible severity endpoints, and progressive fields", async () => {
    render(<HealthQuickLog domain="physical" />);

    expect(screen.getByLabelText("What are you noticing?")).toBeVisible();
    expect(screen.getByText("1/10")).toBeVisible();
    expect(screen.getByText("10/10")).toBeVisible();
    expect(screen.getByDisplayValue("Other")).toBeVisible();
    expect(screen.queryByLabelText("Notes")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "More details" }));
    expect(screen.getByLabelText("When did this start?")).toBeVisible();
    expect(screen.getByLabelText("Notes")).toBeVisible();
  });

  it("uses mental-specific quick-log copy", () => {
    render(<HealthQuickLog domain="mental" />);

    expect(screen.getByLabelText("How are you feeling?")).toBeVisible();
    expect(screen.getByRole("button", { name: "Save feeling" })).toBeVisible();
  });

  it("uses an exact-match issue when selected", async () => {
    findExactHealthIssueMock.mockResolvedValue([
      { id: "existing", display_name: "Headache" },
    ]);
    render(<HealthQuickLog domain="mental" />);

    fireEvent.change(screen.getByLabelText("How are you feeling?"), { target: { value: "Headache" } });
    fireEvent.click(await screen.findByRole("button", { name: "Use existing: Headache" }));
    fireEvent.click(screen.getByRole("button", { name: "Save feeling" }));

    expect(createHealthOccurrenceMock).toHaveBeenCalledWith(
      expect.objectContaining({ domain: "mental", issue_id: "existing", issue_name: undefined }),
    );
  });

  it("retains entered data after save failure", async () => {
    createHealthOccurrenceMock.mockRejectedValueOnce(new Error("offline"));
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), { target: { value: "Swollen legs" } });
    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t save");
    expect(screen.getByDisplayValue("Swollen legs")).toBeVisible();
  });

  it("keeps text after a failed image upload and sends only a retried finalized image", async () => {
    signUploadMock
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ attachment_id: "image-1", upload_url: "https://upload" });
    uploadFileToGcsMock.mockResolvedValue(undefined);
    finalizeAttachmentMock.mockResolvedValue(undefined);
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), { target: { value: "Rash" } });
    fireEvent.change(screen.getByLabelText("Add image"), {
      target: { files: [new File(["image"], "rash.jpg", { type: "image/jpeg" })] },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Retry rash.jpg" }));
    await waitFor(() => expect(finalizeAttachmentMock).toHaveBeenCalledWith("image-1"));
    expect(screen.getByDisplayValue("Rash")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));
    expect(createHealthOccurrenceMock).toHaveBeenCalledWith(
      expect.objectContaining({ issue_name: "Rash", attachment_ids: ["image-1"] }),
    );
  });
});
