import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { VisitBriefBuilder } from "../components/VisitBriefBuilder";
import { VisitBriefPrint } from "../components/VisitBriefPrint";
import { useHealthIssues } from "../hooks/useHealthIssues";
import { useVisitBrief } from "../hooks/useVisitBrief";
import type { HealthDomain, VisitBrief, VisitBriefCreate } from "../types/health";

export function HealthVisitBrief() {
  const [params] = useSearchParams();
  const domain: HealthDomain = params.get("domain") === "mental" ? "mental" : "physical";
  const { issues, loading, getIssue } = useHealthIssues(domain);
  const { create, update, regenerate } = useVisitBrief();
  const [brief, setBrief] = useState<VisitBrief>();
  const [content, setContent] = useState("");
  const domainLabel = domain === "mental" ? "Mental health" : "Physical health";

  const save = async (payload: VisitBriefCreate) => {
    const result = brief ? await update(brief.id, payload) : await create(payload);
    setBrief(result);
    if (!brief) setContent(result.content_text);
  };
  const saveContent = async () => {
    if (brief) await update(brief.id, { content_text: content });
  };
  const replaceContent = async () => {
    if (brief && window.confirm("Replace your edits with a regenerated brief?")) {
      const result = await regenerate(brief.id);
      setBrief(result);
      setContent(result.content_text);
    }
  };

  return (
    <div className="max-w-3xl px-6 py-8">
      <header className="mb-6 border-b border-border-subtle pb-3">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-text-muted">{domainLabel}</p>
        <h1 className="mt-2 font-serif text-2xl text-text-primary">Visit brief</h1>
        <p className="mt-1 text-sm text-text-muted">Prepare the details you want to bring to your appointment.</p>
      </header>

      {loading ? <p className="text-sm text-text-muted">Loading…</p> : <div className="space-y-4">
        <div className={brief ? "print:hidden" : undefined}>
          <VisitBriefBuilder domain={domain} issues={issues} getIssue={getIssue} onSubmit={(payload) => void save(payload)} submitLabel={brief ? "Save changes" : "Create brief"} />
        </div>
        {brief && <>
          <div className="print:hidden">
            <button type="button" onClick={() => void replaceContent()} className="print:hidden text-xs font-medium text-text-muted underline underline-offset-4 hover:text-text-primary">
              Regenerate brief
            </button>
          </div>
          <VisitBriefPrint brief={brief} content={content} onContentChange={setContent} onContentBlur={() => void saveContent()} />
        </>}
      </div>}
    </div>
  );
}
