import { useEffect, useState } from "react";
import { getWidgetData } from "../api/widgets";
import { getWidgetDef } from "../widgets/registry";

interface Props {
  widgetId: string;
}

export function RailWidget({ widgetId }: Props) {
  const def = getWidgetDef(widgetId);
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    getWidgetData(widgetId)
      .then((res) => setData(res.data))
      .catch(() => setError(true));
  }, [widgetId]);

  if (!def) return null;

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
        {def.name}
      </p>
      <div className="text-xs leading-relaxed text-text-secondary">
        {error && <span className="text-text-dim italic">—</span>}
        {!error && !data && <span className="text-text-dim">…</span>}
        {!error && data && renderWidgetBody(widgetId, data)}
      </div>
    </div>
  );
}

function renderWidgetBody(widgetId: string, data: Record<string, unknown>): React.ReactNode {
  const text = (data["text"] as string) ?? (data["summary"] as string) ?? null;
  const items = data["items"] as string[] | undefined;

  if (text) return <p>{text}</p>;
  if (items) {
    return (
      <ul className="space-y-1">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    );
  }
  return <span className="text-text-dim italic">—</span>;
}
