import { useEffect, useState } from "react";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthApi } from "../hooks/useHealthApi";
import type { CommentAttachment } from "../types/comments";
import type {
  HealthAttachment,
  HealthIssueDetail,
  HealthIssueSummary,
} from "../types/health";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { AttachmentThumb } from "./AttachmentThumb";
import { HealthMergeDialog } from "./HealthMergeDialog";
import { HealthOccurrenceEditor } from "./HealthOccurrenceEditor";

const value = (item: string | number | null) =>
  item == null || item === "" ? "not recorded" : item;

function AttachmentDetails({
  attachment,
  onChanged,
  onOpen,
}: {
  attachment: HealthAttachment;
  onChanged: () => void;
  onOpen: () => void;
}) {
  const api = useHealthApi();
  const [caption, setCaption] = useState(attachment.caption ?? "");
  const [bodyArea, setBodyArea] = useState(attachment.body_area_note ?? "");
  const thumb: CommentAttachment = {
    id: attachment.attachment_id,
    mime_type: "image/*",
    width: null,
    height: null,
    size_bytes: null,
  };
  const save = async () => {
    const patch = {
      caption: caption || null,
      body_area_note: bodyArea || null,
    };
    await api.patchHealthAttachment(attachment.id, patch);
    onChanged();
  };

  return (
    <span className="mr-2 inline-block align-top">
      <AttachmentThumb attachment={thumb} onClick={onOpen} />
      <label className="mt-2 block text-xs font-medium text-text-muted">
        Attachment caption
        <input
          aria-label="Attachment caption"
          value={caption}
          onChange={(event) => setCaption(event.target.value)}
          className="mt-1 block w-full rounded border border-border-default bg-bg-page px-2 py-1 text-text-primary outline-none focus:border-accent-gold"
        />
      </label>
      <label className="mt-2 block text-xs font-medium text-text-muted">
        Attachment body area
        <input
          aria-label="Attachment body area"
          value={bodyArea}
          onChange={(event) => setBodyArea(event.target.value)}
          className="mt-1 block w-full rounded border border-border-default bg-bg-page px-2 py-1 text-text-primary outline-none focus:border-accent-gold"
        />
      </label>
      <button
        type="button"
        className="mt-2 text-xs text-text-secondary underline underline-offset-2 hover:text-text-primary"
        onClick={() => void save()}
      >
        Save attachment details
      </button>
    </span>
  );
}

export function HealthIssueCard({
  issue,
  onChanged,
}: {
  issue: HealthIssueSummary;
  onChanged?: () => void;
}) {
  const { role, canManageRecords } = useHealthProfile();
  const api = useHealthApi();
  const shared = role !== "owner";
  const [detail, setDetail] = useState<HealthIssueDetail>();
  const [open, setOpen] = useState(false);
  const [lightbox, setLightbox] = useState<string>();
  const [mergeOpen, setMergeOpen] = useState(false);
  const refresh = () => {
    onChanged?.();
    void api.getHealthIssue(issue.id, {}).then(setDetail);
  };
  const updateStatus = () =>
    issue.status === "resolved"
      ? api.reopenHealthIssue(issue.id)
      : api.resolveHealthIssue(issue.id);

  useEffect(() => {
    if (open) void api.getHealthIssue(issue.id, {}).then(setDetail);
  }, [issue.id, open, api]);

  return (
    <>
      <article className="rounded-lg border border-border-subtle bg-bg-card p-4">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="w-full text-left"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="font-serif text-lg text-text-primary">
                {issue.display_name}
              </h3>
              <p className="mt-1 text-sm text-text-secondary">
                {issue.primary_category} · {issue.reported_day_count} unique
                days · latest {issue.latest_reported_date ?? "not recorded"}
              </p>
            </div>
            <span className="text-xs text-text-muted">
              {open ? "Hide" : "View"}
            </span>
          </div>
          {issue.observed_runs.length > 0 && (
            <p className="mt-2 text-xs text-text-muted">
              Observed{" "}
              {issue.observed_runs
                .map(([start, end]) =>
                  start === end ? start : `${start}–${end}`,
                )
                .join(", ")}
            </p>
          )}
          {!shared && issue.period_overlap && (
            <p className="mt-1 text-xs text-text-muted">
              Period overlap: {issue.period_overlap.overlap_days} days
            </p>
          )}
        </button>
        {issue.status === "resolved" && (
          <p className="mt-2 text-xs text-text-muted">
            Resolved {issue.resolved_at ?? ""}
          </p>
        )}
        {canManageRecords && (
          <div className="mt-3 flex gap-3">
            <button
              type="button"
              onClick={() => void updateStatus().then(onChanged)}
              className="text-xs text-text-secondary underline underline-offset-2 hover:text-text-primary"
            >
              {issue.status === "resolved"
                ? "Reopen concern"
                : "Mark as resolved"}
            </button>
            <button
              type="button"
              onClick={() => setMergeOpen(true)}
              className="text-xs text-text-secondary underline underline-offset-2 hover:text-text-primary"
            >
              Merge or reverse
            </button>
          </div>
        )}
        {open && (
          <div className="mt-4 space-y-4 border-t border-border-subtle pt-4">
            {detail?.occurrences.map((occurrence) => (
              <div key={occurrence.id} className="space-y-2 text-sm">
                <p className="text-text-primary">
                  {occurrence.start_date}
                  {occurrence.end_date ? ` – ${occurrence.end_date}` : ""} ·
                  severity {value(occurrence.severity)}
                </p>
                <p className="text-text-secondary">
                  Body area: {value(occurrence.body_area)} · Impact:{" "}
                  {value(occurrence.impact)}
                </p>
                {occurrence.recorded_by && (
                  <p className="text-xs text-text-muted">
                    Added by {occurrence.recorded_by.name}
                  </p>
                )}
                {!shared && occurrence.source_excerpt && (
                  <blockquote className="border-l-2 border-accent-gold pl-3 text-text-muted">
                    {occurrence.source_excerpt}
                  </blockquote>
                )}
                {!shared && (
                  <div className="flex flex-wrap gap-2">
                    {occurrence.attachments.map((attachment) => (
                      <AttachmentDetails
                        key={attachment.id}
                        attachment={attachment}
                        onChanged={refresh}
                        onOpen={() => setLightbox(attachment.attachment_id)}
                      />
                    ))}
                  </div>
                )}
                {canManageRecords && (
                  <HealthOccurrenceEditor
                    occurrence={occurrence}
                    onChanged={refresh}
                  />
                )}
              </div>
            ))}
          </div>
        )}
        {lightbox && (
          <AttachmentLightbox
            attachmentId={lightbox}
            onClose={() => setLightbox(undefined)}
          />
        )}
      </article>
      {canManageRecords && mergeOpen && (
        <HealthMergeDialog
          issue={issue}
          onClose={() => setMergeOpen(false)}
          onChanged={refresh}
        />
      )}
    </>
  );
}
