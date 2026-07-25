import { useEffect, useState } from "react";
import { getHealthIssue, patchHealthAttachment } from "../api/health";
import type { CommentAttachment } from "../types/api";
import type { HealthAttachment, HealthIssueDetail, HealthIssueSummary } from "../types/health";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { AttachmentThumb } from "./AttachmentThumb";
import { HealthMergeDialog } from "./HealthMergeDialog";
import { HealthOccurrenceEditor } from "./HealthOccurrenceEditor";

const value = (item: string | number | null) => item == null || item === "" ? "not recorded" : item;
function AttachmentDetails({ attachment, onChanged, onOpen }: { attachment: HealthAttachment; onChanged: () => void; onOpen: () => void }) {
  const [caption, setCaption] = useState(attachment.caption ?? ""); const [bodyArea, setBodyArea] = useState(attachment.body_area_note ?? "");
  const thumb: CommentAttachment = { id: attachment.attachment_id, mime_type: "image/*", width: null, height: null, size_bytes: null };
  return <span className="inline-block mr-2 align-top"><AttachmentThumb attachment={thumb} onClick={onOpen} /><label className="block text-xs">Attachment caption<input aria-label="Attachment caption" value={caption} onChange={(e) => setCaption(e.target.value)} className="block border" /></label><label className="block text-xs">Attachment body area<input aria-label="Attachment body area" value={bodyArea} onChange={(e) => setBodyArea(e.target.value)} className="block border" /></label><button type="button" className="text-xs underline" onClick={async () => { await patchHealthAttachment(attachment.id, { caption: caption || null, body_area_note: bodyArea || null }); onChanged(); }}>Save attachment details</button></span>;
}
export function HealthIssueCard({ issue, onChanged }: { issue: HealthIssueSummary; onChanged?: () => void }) {
  const [detail, setDetail] = useState<HealthIssueDetail>(); const [open, setOpen] = useState(false); const [lightbox, setLightbox] = useState<string>(); const [merging, setMerging] = useState(false); const [pendingRefresh, setPendingRefresh] = useState(false);
  const refresh = () => { onChanged?.(); void getHealthIssue(issue.id).then(setDetail); };
  useEffect(() => { if (open) void getHealthIssue(issue.id).then(setDetail); }, [issue.id, open]);
  return <article className="border border-border-subtle rounded-md p-4"><button type="button" onClick={() => setOpen(!open)} className="w-full text-left"><h3 className="font-serif">{issue.display_name}</h3><p className="text-sm text-text-secondary">{issue.primary_category} · {issue.reported_day_count} unique days · latest {issue.latest_reported_date ?? "not recorded"}</p>{issue.observed_runs.length > 0 && <p className="text-xs">Observed {issue.observed_runs.map(([start, end]) => start === end ? start : `${start}–${end}`).join(", ")}</p>}{issue.period_overlap && <p className="text-xs">Period overlap: {issue.period_overlap.overlap_days} days</p>}</button><button type="button" className="mt-2 text-xs underline" onClick={() => { setPendingRefresh(false); setMerging(true); }}>Merge or reverse</button>{open && <div className="mt-3 space-y-3">{detail?.occurrences.map((occurrence) => <div key={occurrence.id} className="border-t pt-2 text-sm"><p>{occurrence.start_date}{occurrence.end_date ? ` – ${occurrence.end_date}` : ""} · severity {value(occurrence.severity)}</p><p>Body area: {value(occurrence.body_area)} · Impact: {value(occurrence.impact)}</p>{occurrence.source_excerpt && <blockquote className="text-text-muted">{occurrence.source_excerpt}</blockquote>}{occurrence.attachments.map((attachment) => <AttachmentDetails key={attachment.id} attachment={attachment} onChanged={refresh} onOpen={() => setLightbox(attachment.attachment_id)} />)}<HealthOccurrenceEditor occurrence={occurrence} onChanged={refresh} /></div>)}</div>}{lightbox && <AttachmentLightbox attachmentId={lightbox} onClose={() => setLightbox(undefined)} />}{merging && <HealthMergeDialog issue={issue} onClose={() => { setMerging(false); if (pendingRefresh) onChanged?.(); }} onChanged={() => setPendingRefresh(true)} />}</article>;
}
