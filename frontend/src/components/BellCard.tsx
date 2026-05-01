import type { Suggestion } from "../types/api";
import { InlineEdit } from "./InlineEdit";

interface Props {
  suggestion: Suggestion;
  onApprove: () => void;
  onDismiss: () => void;
  onEdit: (bodyText: string) => void;
}

export function BellCard({ suggestion, onApprove, onDismiss, onEdit }: Props) {
  const isHighPriority =
    typeof suggestion.parsed_data["priority"] === "number" &&
    (suggestion.parsed_data["priority"] as number) >= 4;

  const timeAgo = formatTimeAgo(suggestion.created_at);

  return (
    <div
      className={`px-4 py-3 border-b border-border-subtle ${
        isHighPriority ? "border-l-[3px] border-l-accent-red" : ""
      }`}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter") onApprove();
        if (e.key === "Escape") onDismiss();
      }}
      role="article"
      aria-label={`${suggestion.type}: ${suggestion.body_text}`}
    >
      <div className="flex items-center gap-2 mb-1">
        <span className="text-[9px] uppercase tracking-[0.1em] text-text-dim font-sans">
          {suggestion.type}
        </span>
        {isHighPriority && (
          <span className="text-[9px] uppercase tracking-[0.1em] text-accent-red font-medium">
            High priority
          </span>
        )}
        {suggestion.input_source_id && (
          <span className="text-[9px] text-text-dim">· from journal</span>
        )}
        <span className="text-[9px] text-text-dim">· {timeAgo}</span>
      </div>

      <div className="mb-2">
        <InlineEdit
          value={suggestion.body_text}
          onSave={onEdit}
          className="text-sm text-text-primary"
        />
      </div>

      {suggestion.goal_name && (
        <p className="text-[11px] text-accent-gold mb-2">
          ↳ linked to {suggestion.goal_name}
        </p>
      )}

      <div className="flex items-center gap-2">
        <button
          onClick={onApprove}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active"
        >
          ✓ Approve
        </button>
        <button
          onClick={onDismiss}
          className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
        >
          ✕
        </button>
      </div>
    </div>
  );
}

function formatTimeAgo(isoDate: string): string {
  const diff = Date.now() - new Date(isoDate).getTime();
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}
