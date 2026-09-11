import type { ViewComponentProps } from "./registry";

export interface GuidelineListViewItem {
  id: string;
  text: string;
  is_hard?: boolean;
  dow_mask?: string;
  status?: string;
}

export interface GuidelineListViewPayload extends Record<string, unknown> {
  guidelines: GuidelineListViewItem[];
}

function dowLabel(mask: string): string {
  if (mask === "MTWTFSS") return "every day";
  if (mask === "MTWTF--") return "weekdays";
  if (mask === "-----SS") return "weekends";

  const days = ["M", "T", "W", "T", "F", "S", "S"];
  const active: string[] = [];
  for (let i = 0; i < mask.length && i < days.length; i++) {
    if (mask[i] !== "-") active.push(days[i]);
  }
  return active.join(", ") || "no days";
}

export function GuidelineListView({
  payload,
}: ViewComponentProps<GuidelineListViewPayload>) {
  const guidelines = payload.guidelines ?? [];
  if (guidelines.length === 0) {
    return <p className="text-sm italic text-text-dim">No guidelines to show.</p>;
  }
  return (
    <ul className="space-y-2" data-testid="guidelines-list-view">
      {guidelines.map((guideline) => (
        <li
          key={guideline.id}
          className={`rounded-md border border-border-subtle bg-bg-card px-3 py-2 shadow-sm ${
            guideline.is_hard ? "border-l-[3px] border-l-accent-red" : ""
          }`}
        >
          <p className="text-sm text-text-primary">{guideline.text}</p>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-text-dim">
            {guideline.dow_mask && <span>Applies {dowLabel(guideline.dow_mask)}</span>}
            {guideline.status && (
              <span className="rounded-pill bg-bg-chip px-2 py-0.5">
                {guideline.status}
              </span>
            )}
            {guideline.is_hard && (
              <span className="rounded-pill bg-bg-chip px-2 py-0.5 text-accent-red">
                hard
              </span>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
