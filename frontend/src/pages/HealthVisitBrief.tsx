import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { VisitBriefBuilder } from "../components/VisitBriefBuilder";
import { VisitBriefPrint } from "../components/VisitBriefPrint";
import { useHealthIssues } from "../hooks/useHealthIssues";
import { useVisitBrief } from "../hooks/useVisitBrief";
import type { HealthDomain, VisitBrief, VisitBriefCreate } from "../types/health";

export function HealthVisitBrief() {
  const [params] = useSearchParams(); const domain: HealthDomain = params.get("domain") === "mental" ? "mental" : "physical";
  const { issues, loading, getIssue } = useHealthIssues(domain); const { create, update, regenerate } = useVisitBrief(); const [brief, setBrief] = useState<VisitBrief>(); const [content, setContent] = useState("");
  const save = async (payload: VisitBriefCreate) => { const result = brief ? await update(brief.id, payload) : await create(payload); setBrief(result); if (!brief) setContent(result.content_text); };
  const saveContent = async () => { if (brief) await update(brief.id, { content_text: content }); };
  const replaceContent = async () => { if (brief && window.confirm("Replace your edits with a regenerated brief?")) { const result = await regenerate(brief.id); setBrief(result); setContent(result.content_text); } };
  if (loading) return <p>Loading…</p>;
  return <div className="max-w-3xl space-y-4"><VisitBriefBuilder domain={domain} issues={issues} getIssue={getIssue} onSubmit={(payload) => void save(payload)} submitLabel={brief ? "Save changes" : "Create brief"} />{brief && <><button type="button" onClick={() => void replaceContent()} className="text-sm underline">Regenerate brief</button><VisitBriefPrint brief={brief} content={content} onContentChange={setContent} onContentBlur={() => void saveContent()} /></>}</div>;
}
