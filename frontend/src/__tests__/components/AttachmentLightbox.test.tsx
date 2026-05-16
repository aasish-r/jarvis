import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { AttachmentLightbox } from "../../components/AttachmentLightbox";

vi.mock("../../api/comments", () => ({
  viewUrl: vi.fn(async () => ({ url: "https://example.com/img.png" })),
}));

describe("AttachmentLightbox", () => {
  it("renders with dialog ARIA attributes", async () => {
    render(<AttachmentLightbox attachmentId="a1" onClose={() => {}} />);
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAttribute("aria-label", "Image preview");
  });

  it("locks body scroll while open and restores on unmount", () => {
    document.body.style.overflow = "auto";
    const { unmount } = render(
      <AttachmentLightbox attachmentId="a1" onClose={() => {}} />,
    );
    expect(document.body.style.overflow).toBe("hidden");
    unmount();
    expect(document.body.style.overflow).toBe("auto");
  });

  it("exposes a labeled close button", async () => {
    render(<AttachmentLightbox attachmentId="a1" onClose={() => {}} />);
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /close image preview/i }),
      ).toBeInTheDocument(),
    );
  });
});
