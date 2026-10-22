import { useRef, useState } from "react";
import {
  finalizeAttachment,
  signUpload,
  uploadFileToGcs,
} from "../api/comments";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthApi } from "../hooks/useHealthApi";
import type { HealthDomain, HealthQuickAddExtraction } from "../types/health";

type Upload = {
  id: string;
  file: File;
  attachmentId?: string;
  uploading: boolean;
  error?: string;
};
type Draft = HealthQuickAddExtraction;
const today = () => new Date().toISOString().slice(0, 10);
const blankDraft = (issue_name = ""): Draft => ({
  issue_name,
  category: null,
  start_date: today(),
  end_date: null,
  time_of_day: null,
  duration_text: null,
  severity: null,
  body_area: null,
  impact: null,
  accompanying: null,
  user_context: null,
  things_tried: null,
  reported_response: null,
  note: null,
});
const PHYSICAL_FIELDS: [keyof Draft, string, string][] = [
  ["issue_name", "Issue", "text"],
  ["category", "Category", "text"],
  ["start_date", "When did this start?", "date"],
  ["end_date", "End date", "date"],
  ["time_of_day", "Time", "time"],
  ["duration_text", "Duration", "text"],
  ["body_area", "Body area", "text"],
  ["impact", "Impact", "text"],
  ["accompanying", "Accompanying symptoms", "text"],
  ["user_context", "Context", "text"],
  ["things_tried", "What did you try?", "text"],
  ["reported_response", "Response", "text"],
];
const MENTAL_FIELDS: [keyof Draft, string, string][] = [
  ["issue_name", "Feeling or concern", "text"],
  ["category", "Category", "text"],
  ["start_date", "When did you first notice this?", "date"],
  ["end_date", "End date", "date"],
  ["time_of_day", "Time", "time"],
  ["duration_text", "Duration", "text"],
  ["body_area", "What’s been on your mind?", "text"],
  ["impact", "Impact on daily life", "text"],
  ["accompanying", "Related experiences", "text"],
  ["user_context", "Context", "text"],
  ["things_tried", "What helped?", "text"],
  ["reported_response", "Response", "text"],
];
const MENTAL_CATEGORIES = [
  "Anxiety and stress",
  "Mood and emotions",
  "Sleep",
  "Energy and motivation",
  "Attention and thought",
  "Other",
];

export function HealthQuickLog({
  domain,
  onSaved,
}: {
  domain: HealthDomain;
  onSaved?: () => void;
}) {
  const { role, canAdd } = useHealthProfile();
  const api = useHealthApi();
  const shared = role !== "owner";
  const prompt =
    domain === "physical" ? "What are you noticing?" : "How are you feeling?";
  const saveLabel = domain === "physical" ? "Save issue" : "Save feeling";
  const inputClass =
    "mt-1 block w-full rounded border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold";
  const fileRef = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<Draft>(blankDraft());
  const [ready, setReady] = useState(false);
  const [matches, setMatches] = useState<
    { id: string; display_name: string }[]
  >([]);
  const [issueId, setIssueId] = useState<string>();
  const [review, setReview] = useState<{
    candidate: { id: string; display_name: string };
  }>();
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [error, setError] = useState<string>();
  const change = <K extends keyof Draft>(key: K, value: Draft[K]) =>
    setDraft((current) => ({ ...current, [key]: value }));

  async function lookup(value: string) {
    setText(value);
    setReady(false);
    setIssueId(undefined);
    setReview(undefined);
    setDraft(blankDraft(value));
    if (!value.trim()) {
      setMatches([]);
      return;
    }
    try {
      setMatches(await api.findExactHealthIssue(domain, value));
    } catch {
      setMatches([]);
    }
  }
  async function upload(item: Upload) {
    setUploads((all) =>
      all.map((x) =>
        x.id === item.id ? { ...x, uploading: true, error: undefined } : x,
      ),
    );
    try {
      const sig = await signUpload(
        item.file.name,
        item.file.type,
        item.file.size,
      );
      await uploadFileToGcs(sig.upload_url, item.file);
      await finalizeAttachment(sig.attachment_id);
      setUploads((all) =>
        all.map((x) =>
          x.id === item.id
            ? { ...x, attachmentId: sig.attachment_id, uploading: false }
            : x,
        ),
      );
    } catch {
      setUploads((all) =>
        all.map((x) =>
          x.id === item.id
            ? { ...x, uploading: false, error: "Upload failed" }
            : x,
        ),
      );
    }
  }
  function addFiles(files: FileList | File[]) {
    Array.from(files).forEach((file) => {
      const item = { id: crypto.randomUUID(), file, uploading: true };
      setUploads((all) => [...all, item]);
      void upload(item);
    });
  }
  function reset() {
    setText("");
    setDraft(blankDraft());
    setReady(false);
    setMatches([]);
    setIssueId(undefined);
    setReview(undefined);
    setUploads([]);
  }
  async function extract() {
    setError(undefined);
    try {
      const extracted = await api.extractHealthQuickAdd(domain, text.trim());
      setDraft({
        ...blankDraft(text),
        ...extracted,
        start_date: extracted.start_date ?? today(),
      });
      setReady(true);
      setMatches([]);
    } catch {
      setError("Couldn’t extract details");
    }
  }
  async function save(selectedIssueId = issueId, separate = false) {
    setError(undefined);
    try {
      const payload = {
        domain,
        issue_id: selectedIssueId,
        issue_name: selectedIssueId ? undefined : draft.issue_name.trim(),
        ...(draft.category && { category: draft.category }),
        ...(separate && { merge_resolution: "separate" as const }),
        start_date: draft.start_date ?? today(),
        end_date: draft.end_date,
        time_of_day: draft.time_of_day,
        duration_text: draft.duration_text,
        severity: draft.severity,
        body_area: draft.body_area,
        impact: draft.impact,
        accompanying: draft.accompanying,
        user_context: draft.user_context,
        things_tried: draft.things_tried,
        reported_response: draft.reported_response,
        note: draft.note,
        attachment_ids: uploads.flatMap((x) =>
          x.attachmentId ? [x.attachmentId] : [],
        ),
      };
      const result = await api.createHealthOccurrence(payload);
      if (result.status === "review") {
        setReview(result);
        return;
      }
      reset();
      onSaved?.();
    } catch (error) {
      setError(api.errorMessage(error));
    }
  }
  const fields = domain === "physical" ? PHYSICAL_FIELDS : MENTAL_FIELDS;

  if (!canAdd) return null;
  return (
    <section className="space-y-4 rounded-lg border border-border-subtle bg-bg-card p-4">
      <div>
        <label className="block text-sm font-medium text-text-primary">
          {prompt}
          <input
            aria-label={prompt}
            value={text}
            onChange={(e) => void lookup(e.target.value)}
            className={inputClass}
            disabled={ready}
          />
        </label>
        {matches.map((match) => (
          <button
            type="button"
            key={match.id}
            onClick={() => {
              setIssueId(match.id);
              setText(match.display_name);
              setDraft(blankDraft(match.display_name));
              setMatches([]);
            }}
            className="mt-2 block text-sm text-text-secondary underline underline-offset-2 hover:text-text-primary"
          >
            Use existing: {match.display_name}
          </button>
        ))}
      </div>
      {error && (
        <div role="alert" className="text-sm text-accent-red">
          {error}
        </div>
      )}
      {!ready ? (
        <div className="flex justify-end">
          <button
            type="button"
            disabled={!text.trim()}
            onClick={() => void extract()}
            className="rounded-md bg-bg-button-primary px-3 py-2 text-sm text-text-oncard-dark disabled:opacity-50"
          >
            Review details
          </button>
        </div>
      ) : (
        <>
          <p className="text-xs text-text-muted">
            Review and edit the extracted details before saving.
          </p>
          {domain === "mental" && (
            <datalist id="mental-categories">
              {MENTAL_CATEGORIES.map((category) => (
                <option key={category} value={category} />
              ))}
            </datalist>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {fields.map(([key, label, type]) => (
              <label key={key} className="text-xs font-medium text-text-muted">
                {label}
                <input
                  aria-label={label}
                  type={type}
                  list={
                    domain === "mental" && key === "category"
                      ? "mental-categories"
                      : undefined
                  }
                  value={draft[key] ?? ""}
                  onChange={(e) => change(key, e.target.value || null)}
                  className={inputClass}
                />
              </label>
            ))}
            <label className="text-xs font-medium text-text-muted">
              {domain === "mental" ? "Intensity" : "Severity"}
              <input
                aria-label={domain === "mental" ? "Intensity" : "Severity"}
                type="number"
                min="1"
                max="10"
                value={draft.severity ?? ""}
                onChange={(e) =>
                  change(
                    "severity",
                    e.target.value ? Number(e.target.value) : null,
                  )
                }
                className={inputClass}
              />
            </label>
            <label className="text-xs font-medium text-text-muted sm:col-span-2">
              Notes
              <textarea
                aria-label="Notes"
                value={draft.note ?? ""}
                onChange={(e) => change("note", e.target.value || null)}
                className={inputClass}
              />
            </label>
          </div>
          {review && (
            <div
              role="status"
              className="rounded-md border border-accent-gold/40 bg-bg-page p-3 text-sm text-text-secondary"
            >
              <p>Is this the same as {review.candidate.display_name}?</p>
              <div className="mt-2 flex gap-2">
                <button
                  type="button"
                  onClick={() => void save(review.candidate.id)}
                  className="rounded-md bg-bg-button-primary px-3 py-1.5 text-text-oncard-dark"
                >
                  Use existing issue
                </button>
                <button
                  type="button"
                  onClick={() => void save(undefined, true)}
                  className="rounded-md border border-border-default px-3 py-1.5 text-text-primary"
                >
                  Save separately
                </button>
              </div>
            </div>
          )}
          {!shared && (
            <div className="flex flex-wrap items-center gap-3 border-t border-border-subtle pt-3">
              <input
                ref={fileRef}
                aria-label="Add image"
                type="file"
                accept="image/*"
                multiple
                className="hidden"
                onChange={(e) => e.target.files && addFiles(e.target.files)}
              />
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                className="text-sm text-text-secondary underline underline-offset-2 hover:text-text-primary"
              >
                Add image
              </button>
              {uploads.map((item) => (
                <div key={item.id} className="text-xs text-text-muted">
                  {item.file.name}{" "}
                  {item.uploading ? (
                    "Uploading…"
                  ) : item.error ? (
                    <button
                      type="button"
                      aria-label={`Retry ${item.file.name}`}
                      onClick={() => void upload(item)}
                      className="underline"
                    >
                      Retry {item.file.name}
                    </button>
                  ) : (
                    "Uploaded"
                  )}
                </div>
              ))}
            </div>
          )}
          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={() => setReady(false)}
              className="text-sm text-text-secondary underline underline-offset-2"
            >
              Edit text
            </button>
            <button
              type="button"
              onClick={() => void save()}
              className="rounded-md bg-bg-button-primary px-3 py-2 text-sm text-text-oncard-dark"
            >
              {saveLabel}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
