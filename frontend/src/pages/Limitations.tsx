import { useState } from "react";
import { useLimitations } from "../hooks/useLimitations";
import type { Limitation } from "../types/api";

function formatDay(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function Limitations() {
  const { limitations, loading, isError, refetch, close } = useLimitations();

  if (loading) {
    return <p className="text-sm italic text-text-dim">Loading...</p>;
  }

  if (isError) {
    return (
      <div className="max-w-[880px] mx-auto">
        <h1 className="font-serif text-[22px] text-text-primary">Limitations</h1>
        <p className="text-sm text-text-muted mt-2">
          Could not load limitations.
        </p>
        <button
          onClick={() => refetch()}
          className="text-xs text-accent-gold hover:underline mt-2"
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="max-w-[880px] mx-auto">
      <div className="mb-6">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          Limitations
        </h1>
        <p className="text-sm text-text-muted mt-2">
          Requests the Assistant could not fulfil, grouped by how often they
          come up.
        </p>
      </div>

      {limitations.length === 0 ? (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
            No open limitations
          </h2>
          <p className="text-sm text-text-muted">
            Everything the Assistant has been asked for, it can do.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {limitations.map((limitation) => (
            <LimitationRow
              key={limitation.id}
              limitation={limitation}
              onClose={() => close(limitation.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function LimitationRow({
  limitation,
  onClose,
}: {
  limitation: Limitation;
  onClose: () => Promise<unknown>;
}) {
  const [closing, setClosing] = useState(false);

  async function handleClose() {
    setClosing(true);
    try {
      await onClose();
    } catch {
      setClosing(false);
    }
  }

  return (
    <div className="bg-bg-card border border-border-default rounded-md p-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="rounded-full bg-accent-gold-pale/50 px-2 py-0.5 text-[11px] font-medium text-accent-gold-dark">
              {limitation.count}×
            </span>
            {limitation.capability_key ? (
              <code className="text-[11px] text-text-dim">
                {limitation.capability_key}
              </code>
            ) : null}
          </div>
          <p className="mt-2 text-sm text-text-primary">{limitation.intent}</p>
          <p className="mt-1 text-[11px] text-text-dim">
            First seen {formatDay(limitation.first_seen_at)} · Last seen{" "}
            {formatDay(limitation.last_seen_at)}
          </p>
        </div>
        <button
          onClick={handleClose}
          disabled={closing}
          className="shrink-0 rounded-md border border-border-default px-3 py-1.5 text-xs text-text-muted hover:text-accent-red disabled:opacity-50"
        >
          {closing ? "Closing..." : "Close"}
        </button>
      </div>
    </div>
  );
}
