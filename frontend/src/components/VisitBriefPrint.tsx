import { useState } from "react";
import type { CommentAttachment } from "../types/api";
import type { VisitBrief } from "../types/health";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { AttachmentThumb } from "./AttachmentThumb";

export function VisitBriefPrint({ brief, content, onContentChange, onContentBlur }: { brief: VisitBrief; content: string; onContentChange: (content: string) => void; onContentBlur?: () => void }) {
  const [openImage, setOpenImage] = useState<string>();
  return <section className="space-y-3 print:border-0"><div><p className="text-sm text-text-muted">Patient-reported visit brief</p>{brief.title && <h2 className="font-serif text-2xl">{brief.title}</h2>}<p className="text-sm">{brief.appointment_date && <>Appointment: {brief.appointment_date} · </>}Selected range: {brief.date_from} to {brief.date_to}</p></div><textarea aria-label="Brief content" value={content} onChange={(e) => onContentChange(e.target.value)} onBlur={onContentBlur} className="min-h-64 w-full whitespace-pre-wrap border rounded p-3 print:border-0" />{brief.image_attachment_ids.length > 0 && <div className="flex gap-2">{brief.image_attachment_ids.map((id) => <AttachmentThumb key={id} attachment={{ id, mime_type: "image/*", width: null, height: null, size_bytes: null } satisfies CommentAttachment} onClick={() => setOpenImage(id)} />)}</div>}<button type="button" onClick={() => window.print()} className="px-3 py-2 rounded border print:hidden">Print</button>{openImage && <AttachmentLightbox attachmentId={openImage} onClose={() => setOpenImage(undefined)} />}</section>;
}
