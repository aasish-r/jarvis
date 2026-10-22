import { useState } from "react";
import type { CommentAttachment } from "../types/comments";
import type { VisitBrief } from "../types/health";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { AttachmentThumb } from "./AttachmentThumb";

export function VisitBriefPrint({
  brief,
  content,
  onContentChange,
  onContentBlur,
}: {
  brief: VisitBrief;
  content: string;
  onContentChange: (content: string) => void;
  onContentBlur?: () => void;
}) {
  const [openImage, setOpenImage] = useState<string>();
  return (
    <section className="space-y-4 rounded-lg border border-border-subtle bg-bg-card p-4 shadow-sm print:border-0 print:bg-transparent print:p-0 print:shadow-none sm:p-5">
      <div>
        <p className="text-xs font-medium uppercase tracking-label text-text-muted">
          Patient-reported visit brief
        </p>
        {brief.title && (
          <h2 className="mt-2 font-serif text-2xl text-text-primary">
            {brief.title}
          </h2>
        )}
        <p className="mt-2 text-sm text-text-secondary">
          {brief.appointment_date && (
            <>Appointment: {brief.appointment_date} · </>
          )}
          Selected range: {brief.date_from} to {brief.date_to}
        </p>
      </div>
      <textarea
        aria-label="Brief content"
        value={content}
        onChange={(e) => onContentChange(e.target.value)}
        onBlur={onContentBlur}
        className="min-h-64 w-full resize-y rounded-md border border-border-default bg-bg-page p-3 text-sm leading-relaxed text-text-primary outline-none focus:border-accent-gold print:border-0 print:bg-transparent print:p-0"
      />
      {brief.image_attachment_ids.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {brief.image_attachment_ids.map((id) => (
            <AttachmentThumb
              key={id}
              attachment={
                {
                  id,
                  mime_type: "image/*",
                  width: null,
                  height: null,
                  size_bytes: null,
                } satisfies CommentAttachment
              }
              onClick={() => setOpenImage(id)}
            />
          ))}
        </div>
      )}
      <button
        type="button"
        onClick={() => window.print()}
        className="rounded-md border border-border-default px-3 py-2 text-xs font-medium text-text-primary hover:border-accent-gold print:hidden"
      >
        Print
      </button>
      {openImage && (
        <AttachmentLightbox
          attachmentId={openImage}
          onClose={() => setOpenImage(undefined)}
        />
      )}
    </section>
  );
}
