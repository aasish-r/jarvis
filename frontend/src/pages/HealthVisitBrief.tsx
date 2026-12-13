import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { VisitBriefBuilder } from "../components/VisitBriefBuilder";
import { VisitBriefPrint } from "../components/VisitBriefPrint";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { useHealthApi } from "../hooks/useHealthApi";
import { useHealthIssues } from "../hooks/useHealthIssues";
import { useVisitBrief } from "../hooks/useVisitBrief";
import { useConfirm } from "../ui";
import type {
  VisitBrief,
  VisitBriefCreate,
  VisitBriefScope,
} from "../types/health";

export function HealthVisitBrief() {
  const { profile, role, canManageBriefs } = useHealthProfile();
  const api = useHealthApi();
  const confirm = useConfirm();
  const shared = role !== "owner";
  const [params] = useSearchParams();
  const domain: VisitBriefScope =
    params.get("domain") === "combined"
      ? "combined"
      : params.get("domain") === "mental"
        ? "mental"
        : "physical";
  const physical = useHealthIssues("physical", {}, domain !== "mental");
  const mental = useHealthIssues("mental", {}, domain !== "physical");
  const selected = domain === "mental" ? mental : physical;
  const issues =
    domain === "combined"
      ? [...physical.issues, ...mental.issues]
      : selected.issues;
  const loading =
    domain === "combined"
      ? physical.loading || mental.loading
      : selected.loading;
  const isError =
    domain === "combined"
      ? physical.isError || mental.isError
      : selected.isError;
  const getIssue = selected.getIssue;
  const { create, update, regenerate } = useVisitBrief();
  const [brief, setBrief] = useState<VisitBrief>();
  const [content, setContent] = useState("");
  const [error, setError] = useState<string>();
  const domainLabel =
    domain === "combined"
      ? "Whole health"
      : domain === "mental"
        ? "Mental health"
        : "Physical health";

  const save = async (payload: VisitBriefCreate) => {
    setError(undefined);
    try {
      const result = brief
        ? await update(brief.id, payload)
        : await create(payload);
      setBrief(result);
      if (!brief) setContent(result.content_text);
    } catch (error) {
      setError(api.errorMessage(error));
    }
  };
  const saveContent = async () => {
    if (!brief) return;
    setError(undefined);
    try {
      await update(brief.id, { content_text: content });
    } catch (error) {
      setError(api.errorMessage(error));
    }
  };
  const replaceContent = async () => {
    if (
      brief &&
      (await confirm({
        title: "Replace your edits with a regenerated brief?",
        confirmLabel: "Replace",
      }))
    ) {
      setError(undefined);
      try {
        const result = await regenerate(brief.id);
        setBrief(result);
        setContent(result.content_text);
      } catch (error) {
        setError(api.errorMessage(error));
      }
    }
  };

  return (
    <div className="max-w-3xl px-6 py-8">
      <header className="mb-6 border-b border-border-subtle pb-3">
        <p className="text-xs font-medium text-text-muted">
          {shared && profile ? `${profile.name}’s ${domainLabel}` : domainLabel}
        </p>
        <h1 className="mt-2 font-serif text-2xl text-text-primary">
          Visit brief
        </h1>
        <p className="mt-1 text-sm text-text-muted">
          Prepare the details you want to bring to your appointment.
        </p>
      </header>

      {error && (
        <p role="alert" className="mb-4 text-sm text-accent-red">
          {error}
        </p>
      )}
      {!canManageBriefs ? (
        <p className="text-sm text-text-muted">
          You don&apos;t have permission to prepare a visit brief for this
          profile.
        </p>
      ) : loading ? (
        <p className="text-sm text-text-muted">Loading…</p>
      ) : isError ? (
        <p className="text-sm text-text-muted">
          Couldn&apos;t load open concerns.{" "}
          <button
            type="button"
            onClick={() => {
              if (domain !== "mental") void physical.refetch();
              if (domain !== "physical") void mental.refetch();
            }}
            className="underline underline-offset-2 hover:text-text-primary"
          >
            Retry
          </button>
        </p>
      ) : (
        <div className="space-y-4">
          <div className={brief ? "print:hidden" : undefined}>
            <VisitBriefBuilder
              domain={domain}
              issues={issues}
              getIssue={getIssue}
              onSubmit={(payload) => void save(payload)}
              submitLabel={brief ? "Save changes" : "Create brief"}
              allowPeriod={!shared}
              allowAttachments={!shared}
              allowExcerpts={!shared}
            />
          </div>
          {brief && (
            <>
              <div className="print:hidden">
                <button
                  type="button"
                  onClick={() => void replaceContent()}
                  className="print:hidden text-xs font-medium text-text-muted underline underline-offset-4 hover:text-text-primary"
                >
                  Regenerate brief
                </button>
              </div>
              <VisitBriefPrint
                brief={brief}
                content={content}
                onContentChange={setContent}
                onContentBlur={() => void saveContent()}
              />
            </>
          )}
        </div>
      )}
    </div>
  );
}
