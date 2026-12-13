import { useState } from "react";
import { useHealthProfile } from "../../contexts/HealthProfileContext";
import { useConditionDetail } from "../../hooks/useConditionDetail";
import { Button, LoadingText, Text } from "../../ui";
import { HealthMergeDialog } from "../HealthMergeDialog";
import { HealthOccurrenceEditor } from "../HealthOccurrenceEditor";

const SHOWN = 10;

function dayLabel(date: string): string {
  return new Date(date + "T12:00:00").toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

/**
 * `Episodes ▾` on a condition card (#555 T11): the condition's recent episodes,
 * newest first (day and severity; the notes read on the card), each editable or deletable in place, and
 * the condition mergeable into another (Done, Archive and Delete are on the
 * card's ⋯ menu). Edit, delete and merge show only for a
 * role that may manage records (the owner or a manager); a view-only viewer
 * reads the list. The writes go through the health API, whose `health` Effect
 * refreshes the page query, so the card, chart and Needs attention follow.
 */
export function ConditionEpisodes({ issueId }: { issueId: string }) {
  const { canManageRecords } = useHealthProfile();
  const [mergeOpen, setMergeOpen] = useState(false);
  const { data, isLoading, isError, refetch } = useConditionDetail(issueId);

  if (isLoading) return <LoadingText />;
  if (isError || !data)
    return (
      <Text variant="label" tone="muted">
        Episodes could not be loaded.
      </Text>
    );

  const episodes = [...data.occurrences]
    .sort(
      (a, b) =>
        b.start_date.localeCompare(a.start_date) ||
        b.created_at.localeCompare(a.created_at),
    )
    .slice(0, SHOWN);

  return (
    <section
      aria-label={`${data.display_name} episodes`}
      className="space-y-3 border-t border-border-subtle pt-3"
    >
      {episodes.length === 0 ? (
        <Text variant="label" tone="muted">
          No episodes recorded.
        </Text>
      ) : (
        <ul className="space-y-3">
          {episodes.map((episode) => (
            <li key={episode.id} className="space-y-1">
              <Text variant="body">
                {dayLabel(episode.start_date)} ·{" "}
                {episode.severity == null
                  ? "severity not recorded"
                  : `severity ${episode.severity} of 10`}
              </Text>
              {episode.issue_id === issueId ? (
                <HealthOccurrenceEditor
                  occurrence={episode}
                  onChanged={() => void refetch()}
                />
              ) : (
                // Recorded under a condition merged into this one: the domain
                // refuses writes through a merge, so offer none.
                <Text variant="label" tone="muted">
                  Recorded under a merged name
                </Text>
              )}
            </li>
          ))}
        </ul>
      )}
      {canManageRecords ? (
        <div className="flex flex-wrap gap-3">
          <Button variant="text" onClick={() => setMergeOpen(true)}>
            Merge into another condition
          </Button>
        </div>
      ) : null}
      {canManageRecords && mergeOpen ? (
        <HealthMergeDialog
          issue={data}
          onClose={() => setMergeOpen(false)}
          onChanged={() => void refetch()}
        />
      ) : null}
    </section>
  );
}
