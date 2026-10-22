import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const {
  createHealthOccurrenceMock,
  extractHealthQuickAddMock,
  findExactHealthIssueMock,
  signUploadMock,
  uploadFileToGcsMock,
  finalizeAttachmentMock,
  useHealthProfileMock,
} = vi.hoisted(() => ({
  createHealthOccurrenceMock: vi.fn(),
  extractHealthQuickAddMock: vi.fn(),
  findExactHealthIssueMock: vi.fn(),
  signUploadMock: vi.fn(),
  uploadFileToGcsMock: vi.fn(),
  finalizeAttachmentMock: vi.fn(),
  useHealthProfileMock: vi.fn(),
}));

vi.mock("../../api/health", () => ({
  createHealthApi: (profileUserId?: string) => ({
    profileUserId,
    createHealthOccurrence: (payload: unknown) =>
      profileUserId
        ? createHealthOccurrenceMock(payload, profileUserId)
        : createHealthOccurrenceMock(payload),
    extractHealthQuickAdd: (domain: string, text: string) =>
      profileUserId
        ? extractHealthQuickAddMock(domain, text, profileUserId)
        : extractHealthQuickAddMock(domain, text),
    findExactHealthIssue: (domain: string, name: string) =>
      profileUserId
        ? findExactHealthIssueMock(domain, name, profileUserId)
        : findExactHealthIssueMock(domain, name),
    errorMessage: (error: { response?: { status?: number } }) =>
      profileUserId && error?.response?.status === 404
        ? "Access changed. Choose another profile."
        : "Couldn’t save",
  }),
}));
vi.mock("../../api/comments", () => ({
  signUpload: signUploadMock,
  uploadFileToGcs: uploadFileToGcsMock,
  finalizeAttachment: finalizeAttachmentMock,
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

import { HealthQuickLog } from "../../components/HealthQuickLog";

describe("HealthQuickLog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    findExactHealthIssueMock.mockResolvedValue([]);
    extractHealthQuickAddMock.mockImplementation(async (_domain, text) => ({
      issue_name: text,
    }));
    createHealthOccurrenceMock.mockResolvedValue({});
    useHealthProfileMock.mockReturnValue({ role: "owner", canAdd: true });
  });

  it("asks for a detail review before saving", async () => {
    render(<HealthQuickLog domain="physical" />);

    expect(screen.getByLabelText("What are you noticing?")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Review details" }),
    ).toBeDisabled();
  });

  it("uses mental-specific quick-log copy", () => {
    render(<HealthQuickLog domain="mental" />);

    expect(screen.getByLabelText("How are you feeling?")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Review details" }),
    ).toBeVisible();
  });

  it("uses mental-specific detail prompts after review", async () => {
    render(<HealthQuickLog domain="mental" />);

    fireEvent.change(screen.getByLabelText("How are you feeling?"), {
      target: { value: "Overwhelmed" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));

    expect(await screen.findByLabelText("Feeling or concern")).toBeVisible();
    expect(screen.getByLabelText("What’s been on your mind?")).toBeVisible();
    expect(screen.getByLabelText("Impact on daily life")).toBeVisible();
    expect(screen.getByLabelText("Related experiences")).toBeVisible();
    expect(screen.getByLabelText("What helped?")).toBeVisible();
    expect(screen.getByLabelText("Intensity")).toBeVisible();
    expect(screen.getByLabelText("Category")).toHaveAttribute(
      "list",
      "mental-categories",
    );
    expect(screen.queryByLabelText("Body area")).not.toBeInTheDocument();
  });

  it("extracts free text into editable fields before saving", async () => {
    extractHealthQuickAddMock.mockResolvedValue({
      issue_name: "Leg swelling",
      body_area: "legs",
      user_context: "after workout",
    });
    createHealthOccurrenceMock.mockResolvedValue({ status: "saved" });
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Legs swelling after workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));

    expect(await screen.findByDisplayValue("legs")).toBeVisible();
    expect(screen.getByDisplayValue("after workout")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Body area"), {
      target: { value: "both calves" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));

    expect(createHealthOccurrenceMock).toHaveBeenCalledWith(
      expect.objectContaining({
        issue_name: "Leg swelling",
        body_area: "both calves",
      }),
    );
  });

  it("uses an exact-match issue when selected", async () => {
    findExactHealthIssueMock.mockResolvedValue([
      { id: "existing", display_name: "Headache" },
    ]);
    render(<HealthQuickLog domain="mental" />);

    fireEvent.change(screen.getByLabelText("How are you feeling?"), {
      target: { value: "Headache" },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: "Use existing: Headache" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    await screen.findByRole("button", { name: "Save feeling" });
    fireEvent.click(screen.getByRole("button", { name: "Save feeling" }));

    expect(createHealthOccurrenceMock).toHaveBeenCalledWith(
      expect.objectContaining({
        domain: "mental",
        issue_id: "existing",
        issue_name: undefined,
      }),
    );
    expect(createHealthOccurrenceMock.mock.calls[0][0]).not.toHaveProperty(
      "category",
    );
  });

  it("retains entered data after save failure", async () => {
    createHealthOccurrenceMock.mockRejectedValue(new Error("offline"));
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Swollen legs" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    await screen.findByRole("button", { name: "Save issue" });
    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t save");
    expect(screen.getByLabelText("What are you noticing?")).toHaveValue(
      "Swollen legs",
    );
  });

  it("shows access changed and preserves a shared draft after a 404", async () => {
    useHealthProfileMock.mockReturnValue({
      profile: { user_id: "owner-2" },
      role: "contributor",
      canAdd: true,
    });
    createHealthOccurrenceMock.mockRejectedValue({ response: { status: 404 } });
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Swollen legs" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    await screen.findByRole("button", { name: "Save issue" });
    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Access changed. Choose another profile.",
    );
    expect(screen.getByLabelText("What are you noticing?")).toHaveValue(
      "Swollen legs",
    );
  });

  it("offers to use an uncertain existing issue or save separately", async () => {
    createHealthOccurrenceMock
      .mockResolvedValueOnce({
        status: "review",
        candidate: { id: "headache", display_name: "Headache" },
      })
      .mockResolvedValue({ status: "saved" });
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Head pressure" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    await screen.findByRole("button", { name: "Save issue" });
    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));

    expect(
      await screen.findByText("Is this the same as Headache?"),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Use existing issue" }));

    expect(createHealthOccurrenceMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ issue_id: "headache", issue_name: undefined }),
    );
  });

  it("saves separately after an uncertain match", async () => {
    createHealthOccurrenceMock
      .mockResolvedValueOnce({
        status: "review",
        candidate: { id: "headache", display_name: "Headache" },
      })
      .mockResolvedValue({ status: "saved" });
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Head pressure" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    await screen.findByRole("button", { name: "Save issue" });
    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Save separately" }),
    );

    expect(createHealthOccurrenceMock).toHaveBeenLastCalledWith(
      expect.objectContaining({
        issue_name: "Head pressure",
        merge_resolution: "separate",
      }),
    );
  });

  it("keeps text after a failed image upload and sends only a retried finalized image", async () => {
    signUploadMock
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({
        attachment_id: "image-1",
        upload_url: "https://upload",
      });
    uploadFileToGcsMock.mockResolvedValue(undefined);
    finalizeAttachmentMock.mockResolvedValue(undefined);
    render(<HealthQuickLog domain="physical" />);

    fireEvent.change(screen.getByLabelText("What are you noticing?"), {
      target: { value: "Rash" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review details" }));
    await screen.findByRole("button", { name: "Save issue" });
    fireEvent.change(screen.getByLabelText("Add image"), {
      target: {
        files: [new File(["image"], "rash.jpg", { type: "image/jpeg" })],
      },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: "Retry rash.jpg" }),
    );
    await waitFor(() =>
      expect(finalizeAttachmentMock).toHaveBeenCalledWith("image-1"),
    );
    expect(screen.getByLabelText("What are you noticing?")).toHaveValue("Rash");

    fireEvent.click(screen.getByRole("button", { name: "Save issue" }));
    expect(createHealthOccurrenceMock).toHaveBeenCalledWith(
      expect.objectContaining({
        issue_name: "Rash",
        attachment_ids: ["image-1"],
      }),
    );
  });
});
