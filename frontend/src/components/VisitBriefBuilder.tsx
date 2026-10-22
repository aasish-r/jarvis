import { useEffect, useState } from "react";
import type {
  HealthDomain,
  HealthIssueDetail,
  HealthIssueSummary,
  VisitBriefCreate,
  VisitBriefScope,
} from "../types/health";

type Props = {
  domain: VisitBriefScope;
  issues: HealthIssueSummary[];
  getIssue: (id: string) => Promise<HealthIssueDetail>;
  onSubmit: (payload: VisitBriefCreate) => void;
  submitLabel?: string;
  allowPeriod?: boolean;
  allowAttachments?: boolean;
  allowExcerpts?: boolean;
};

const today = () => new Date().toISOString().slice(0, 10);
const fieldClass =
  "mt-1 w-full rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary outline-none focus:border-accent-gold";
const optionClass =
  "flex items-start gap-2 rounded-md px-2 py-1.5 text-sm text-text-secondary hover:bg-bg-page";

export function VisitBriefBuilder({
  domain,
  issues,
  getIssue,
  onSubmit,
  submitLabel = "Create brief",
  allowPeriod = true,
  allowAttachments = true,
  allowExcerpts = true,
}: Props) {
  const [title, setTitle] = useState("");
  const [appointmentDate, setAppointmentDate] = useState("");
  const [dateFrom, setDateFrom] = useState(today);
  const [dateTo, setDateTo] = useState(today);
  const [issueIds, setIssueIds] = useState<string[]>([]);
  const [period, setPeriod] = useState(true);
  const [interventions, setInterventions] = useState(true);
  const [excerpts, setExcerpts] = useState(true);
  const [excerptIds, setExcerptIds] = useState<string[]>([]);
  const [imageIds, setImageIds] = useState<string[]>([]);
  const [helpNote, setHelpNote] = useState("");
  const [details, setDetails] = useState<HealthIssueDetail[]>([]);

  useEffect(() => {
    void Promise.all(issueIds.map(getIssue)).then((items) =>
      setDetails(
        items.filter((item): item is HealthIssueDetail => Boolean(item)),
      ),
    );
  }, [getIssue, issueIds]);
  const toggle = (ids: string[], id: string) =>
    ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id];
  const submit = () =>
    onSubmit({
      domain,
      title: title || null,
      appointment_date: appointmentDate || null,
      date_from: dateFrom,
      date_to: dateTo,
      issue_ids: issueIds,
      include_period_overlap: allowPeriod && period,
      include_interventions: interventions,
      include_excerpts: allowExcerpts && excerpts,
      excerpt_occurrence_ids: allowExcerpts && excerpts ? excerptIds : [],
      image_attachment_ids: allowAttachments ? imageIds : [],
      help_note: helpNote || null,
    });

  return (
    <section className="rounded-lg border border-border-subtle bg-bg-card p-4 shadow-sm sm:p-5">
      <div className="mb-5">
        <h2 className="font-serif text-xl text-text-primary">Brief details</h2>
        <p className="mt-1 text-sm text-text-muted">
          Choose the time range and the context to include.
        </p>
      </div>
      <div className="space-y-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-xs font-medium text-text-muted">
            Brief title
            <input
              aria-label="Brief title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className={fieldClass}
            />
          </label>
          <label className="block text-xs font-medium text-text-muted">
            Appointment date
            <input
              aria-label="Appointment date"
              type="date"
              value={appointmentDate}
              onChange={(e) => setAppointmentDate(e.target.value)}
              className={fieldClass}
            />
          </label>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-xs font-medium text-text-muted">
            From
            <input
              aria-label="From"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className={fieldClass}
            />
          </label>
          <label className="block text-xs font-medium text-text-muted">
            To
            <input
              aria-label="To"
              type="date"
              min={dateFrom}
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className={fieldClass}
            />
          </label>
        </div>
        <fieldset className="border-t border-border-subtle pt-4">
          <legend className="text-sm font-medium text-text-primary">
            Issues
          </legend>
          {(["physical", "mental"] as HealthDomain[])
            .filter(
              (issueDomain) => domain === "combined" || domain === issueDomain,
            )
            .map((issueDomain) => (
              <div key={issueDomain} className="mt-2 space-y-1">
                {domain === "combined" && (
                  <h3 className="text-sm font-medium text-text-primary">
                    Open {issueDomain} concerns
                  </h3>
                )}
                {issues
                  .filter((issue) => issue.domain === issueDomain)
                  .map((issue) => (
                    <label key={issue.id} className={optionClass}>
                      <input
                        type="checkbox"
                        checked={issueIds.includes(issue.id)}
                        onChange={() => setIssueIds(toggle(issueIds, issue.id))}
                      />{" "}
                      <span>{issue.display_name}</span>
                    </label>
                  ))}
              </div>
            ))}
        </fieldset>
        <fieldset className="border-t border-border-subtle pt-4">
          <legend className="text-sm font-medium text-text-primary">
            Include
          </legend>
          <div className="mt-2 space-y-1">
            {allowPeriod && (
              <label className={optionClass}>
                <input
                  type="checkbox"
                  checked={period}
                  onChange={(e) => setPeriod(e.target.checked)}
                />{" "}
                <span>Include cycle timing</span>
              </label>
            )}
            <label className={optionClass}>
              <input
                type="checkbox"
                checked={interventions}
                onChange={(e) => setInterventions(e.target.checked)}
              />{" "}
              <span>Include interventions</span>
            </label>
            {allowExcerpts && (
              <label className={optionClass}>
                <input
                  type="checkbox"
                  checked={excerpts}
                  onChange={(e) => setExcerpts(e.target.checked)}
                />{" "}
                <span>Include excerpts</span>
              </label>
            )}
          </div>
        </fieldset>
        {allowExcerpts &&
          excerpts &&
          details.flatMap((detail) =>
            detail.occurrences
              .filter((occurrence) => occurrence.source_excerpt)
              .map((occurrence) => (
                <label key={occurrence.id} className={optionClass}>
                  <input
                    type="checkbox"
                    checked={excerptIds.includes(occurrence.id)}
                    onChange={() =>
                      setExcerptIds(toggle(excerptIds, occurrence.id))
                    }
                  />{" "}
                  <span>Include excerpt: {occurrence.source_excerpt}</span>
                </label>
              )),
          )}
        {allowAttachments &&
          details.flatMap((detail) =>
            detail.occurrences.flatMap((occurrence) =>
              occurrence.attachments.map((attachment) => (
                <label key={attachment.attachment_id} className={optionClass}>
                  <input
                    type="checkbox"
                    checked={imageIds.includes(attachment.attachment_id)}
                    onChange={() =>
                      setImageIds(toggle(imageIds, attachment.attachment_id))
                    }
                  />{" "}
                  <span>
                    Include image:{" "}
                    {attachment.caption || attachment.attachment_id}
                  </span>
                </label>
              )),
            ),
          )}
        <label className="block text-xs font-medium text-text-muted">
          Help note
          <textarea
            aria-label="Help note"
            value={helpNote}
            onChange={(e) => setHelpNote(e.target.value)}
            className={`${fieldClass} min-h-24 resize-y`}
          />
        </label>
        <button
          type="button"
          disabled={!issueIds.length || dateTo < dateFrom}
          onClick={submit}
          className="rounded-md bg-bg-button-primary px-4 py-2 text-xs font-medium text-text-oncard-dark hover:bg-bg-button-primary-hover disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitLabel}
        </button>
      </div>
    </section>
  );
}
