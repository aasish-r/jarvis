import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useHealthProfile } from "../../contexts/HealthProfileContext";
import { useConditionDetail } from "../../hooks/useConditionDetail";
import { useHealthApi } from "../../hooks/useHealthApi";
import { todayLocalIso } from "../../lib/dates";
import { formatDay } from "../../lib/healthChart";
import { queryKeys } from "../../lib/queryKeys";
import { Button, Text, Textarea } from "../../ui";
import { ExpandableNotes } from "../ExpandableNotes";

/**
 * A condition's notes (#576): the episode `note` text, newest first, like a
 * goal's progress notes. The latest 3 show; "N earlier notes" expands in
 * place. "Add a note" creates an episode for today carrying the note, so the
 * condition's history stays one list of episodes.
 */
export function ConditionNotes({ issueId }: { issueId: string }) {
  const api = useHealthApi();
  const queryClient = useQueryClient();
  const { canManageRecords } = useHealthProfile();
  const { data } = useConditionDetail(issueId);
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!data) return null;

  const notes = data.occurrences
    .filter((episode) => episode.note?.trim())
    .sort(
      (a, b) =>
        b.start_date.localeCompare(a.start_date) ||
        b.created_at.localeCompare(a.created_at),
    );

  const save = async () => {
    const note = text.trim();
    if (!note) return;
    setSaving(true);
    setError(null);
    try {
      await api.createHealthOccurrence({
        domain: data.domain,
        issue_id: data.id,
        start_date: todayLocalIso(),
        note,
      });
      setText("");
      setAdding(false);
      await queryClient.invalidateQueries({
        queryKey: queryKeys.health.all(),
      });
    } catch (e) {
      setError(api.errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      aria-label={`${data.display_name} notes`}
      className="space-y-2 border-t border-border-subtle pt-3"
    >
      {notes.length > 0 ? (
        <ExpandableNotes
          items={notes}
          renderItem={(episode) => (
            <div data-testid="condition-note">
              <Text as="p" variant="muted">
                {formatDay(episode.start_date)}
              </Text>
              <Text as="p" variant="prose">
                {episode.note}
              </Text>
            </div>
          )}
        />
      ) : (
        <Text variant="label" tone="muted">
          No notes yet.
        </Text>
      )}
      {canManageRecords && !adding ? (
        <Button variant="text" size="sm" onClick={() => setAdding(true)}>
          Add a note
        </Button>
      ) : null}
      {adding ? (
        <div className="space-y-2">
          <Textarea
            aria-label={`New note on ${data.display_name}`}
            rows={3}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <div className="flex gap-2">
            <Button
              size="sm"
              loading={saving}
              disabled={!text.trim()}
              onClick={() => void save()}
            >
              Save note
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setAdding(false);
                setText("");
                setError(null);
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
      {error ? (
        <Text variant="label" tone="danger" role="alert">
          {error}
        </Text>
      ) : null}
    </section>
  );
}
