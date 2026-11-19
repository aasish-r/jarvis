import { useState } from "react";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { Button, Chip, EmptyState, Input, SectionLabel, Text } from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export type MemoryGroupKey =
  | "people_home"
  | "rhythms"
  | "preferences"
  | "money"
  | "other";

export interface MemoryListViewItem {
  id: string;
  text: string;
  category: string;
  /** Preformatted server-side ("You told me · 12 Oct"); rendered verbatim. */
  provenance: string;
  /** Preformatted server-side ("Tue 28 Oct, 10:00"); null when there is no schedule. */
  next: string | null;
}

export interface MemoryListViewGroup {
  key: MemoryGroupKey;
  label: string;
  items: MemoryListViewItem[];
}

export interface MemoryListViewPayload extends Record<string, unknown> {
  groups: MemoryListViewGroup[];
  total: number;
  enabled: boolean;
}

/** The quiet line both surfaces end on: memory has no add form, conversation is the way in. */
const FOOTER_COPY =
  "Jarvis only knows what you tell it. Ask it to remember something →";
const PAUSED_COPY =
  "Memory is paused — Jarvis won't add new facts. What it knows stays here until you forget it.";

/**
 * The Assistant's remembered facts, grouped and editable (#290).
 *
 * One component serves the conversation Pane and the Settings section: the
 * Pane passes the server's preformatted payload, the Settings panel builds the
 * same shape from its own REST read. Edit and Forget are view actions
 * (`memory.update` / `memory.forget`), so a Workspace without a trust spine
 * simply renders the read-only list.
 */
export function MemoryListView({
  payload,
  componentId,
  actions,
  onActionComplete,
}: ViewComponentProps<MemoryListViewPayload>) {
  const viewActions = useViewActions();
  const { run, busyKey } = useViewActionInvoker(componentId, actions);
  const groups = payload.groups ?? [];
  const total =
    payload.total ??
    groups.reduce((count, group) => count + group.items.length, 0);
  const enabled = payload.enabled !== false;
  const canInvoke = Boolean(componentId && viewActions);
  const editAction = canInvoke ? actions?.edit : undefined;
  const forgetAction = canInvoke ? actions?.forget : undefined;
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  // Local overlays so a Pane (which receives its payload from an earlier
  // assistant turn) reflects an edit/forget immediately, the way the
  // GuidelineListView keeps its own strictness state. A Workspace refetch
  // returns the same values, so the overlay never fights the server.
  const [textById, setTextById] = useState<Record<string, string>>({});
  const [forgottenIds, setForgottenIds] = useState<Record<string, boolean>>({});

  const visibleGroups = groups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => !forgottenIds[item.id]),
    }))
    .filter((group) => group.items.length > 0);
  const visibleTotal = visibleGroups.reduce(
    (count, group) => count + group.items.length,
    0,
  );

  function startEdit(item: MemoryListViewItem) {
    setEditingId(item.id);
    setDraft(textById[item.id] ?? item.text);
  }

  function cancelEdit() {
    setEditingId(null);
    setDraft("");
  }

  async function saveEdit(item: MemoryListViewItem) {
    const text = draft.trim();
    if (!text) return;
    // One write through the shared lifecycle: the invoker owns the allowlist
    // guard and the failure toast, so a rejected edit is no longer silent.
    const result = await run({
      actionId: "edit",
      itemId: item.id,
      params: { memory_id: item.id, text },
      failureMessage: "Couldn't save that change. Try again.",
    });
    // Keep the row open when the write could not run (or awaits confirmation).
    if (!result || result.status === "pending") return;
    setTextById((prev) => ({ ...prev, [item.id]: text }));
    setEditingId(null);
    setDraft("");
    onActionComplete?.();
  }

  function forget(item: MemoryListViewItem) {
    void run({
      actionId: "forget",
      itemId: item.id,
      params: { memory_id: item.id },
      failureMessage: "Couldn't forget that fact. Try again.",
      onSuccess: (result) => {
        if (result.status === "pending") return;
        setForgottenIds((prev) => ({ ...prev, [item.id]: true }));
        onActionComplete?.();
      },
    });
  }

  const footer = (
    <Text
      variant="label"
      as="p"
      className="mt-3 border-t border-border-subtle pt-3"
    >
      {FOOTER_COPY}
    </Text>
  );

  if (total === 0 || visibleTotal === 0) {
    return (
      <div data-testid="memory-list-view">
        <EmptyState>
          Nothing yet. Tell Jarvis something worth remembering — try “the maid
          comes Tuesdays and Fridays around 10” or “I hate morning meetings”.
        </EmptyState>
        {footer}
      </div>
    );
  }

  return (
    <div data-testid="memory-list-view">
      {!enabled && (
        <Text variant="muted" as="p" className="mb-2">
          {PAUSED_COPY}
        </Text>
      )}
      {visibleGroups.map((group) => (
        <section
          key={group.key}
          aria-label={group.label}
          data-testid={`memory-group-${group.key}`}
        >
          <div className="flex items-center gap-2 pt-2">
            <SectionLabel as="h3">{group.label}</SectionLabel>
            <span aria-hidden="true" className="h-px flex-1 bg-border-subtle" />
            <Text variant="label">{group.items.length}</Text>
          </div>
          <ul>
            {group.items.map((item) => {
              const isEditing = editingId === item.id;
              return (
                <li
                  key={item.id}
                  className="border-b border-border-subtle py-2.5 last:border-b-0"
                  data-testid={`memory-row-${item.id}`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      {isEditing ? (
                        <form
                          className="flex flex-wrap items-start gap-2"
                          onSubmit={(event) => {
                            event.preventDefault();
                            void saveEdit(item);
                          }}
                        >
                          <Input
                            autoFocus
                            className="min-w-0 flex-1"
                            value={draft}
                            aria-label="Edit remembered fact"
                            data-testid={`memory-edit-input-${item.id}`}
                            onChange={(event) => setDraft(event.target.value)}
                            onKeyDown={(event) => {
                              if (event.key === "Escape") {
                                event.preventDefault();
                                cancelEdit();
                              }
                            }}
                          />
                          <Button
                            type="submit"
                            size="sm"
                            disabled={draft.trim() === ""}
                            loading={busyKey === `edit:${item.id}`}
                            data-testid={`memory-action-save-${item.id}`}
                          >
                            Save
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            data-testid={`memory-action-cancel-${item.id}`}
                            onClick={cancelEdit}
                          >
                            Cancel
                          </Button>
                        </form>
                      ) : (
                        <>
                          <Text variant="body-strong" as="p">
                            {textById[item.id] ?? item.text}
                          </Text>
                          <div className="mt-1 flex flex-wrap items-center gap-2">
                            <Text variant="label">{item.provenance}</Text>
                            {item.next && (
                              <Chip variant="gold" size="sm">
                                Next: {item.next}
                              </Chip>
                            )}
                          </div>
                        </>
                      )}
                    </div>
                    {!isEditing && (editAction || forgetAction) && (
                      <div className="flex shrink-0 items-center gap-1">
                        {editAction && (
                          <Button
                            variant="ghost"
                            size="sm"
                            data-testid={`memory-action-edit-${item.id}`}
                            onClick={() => startEdit(item)}
                          >
                            {editAction.label}
                          </Button>
                        )}
                        {forgetAction && (
                          <Button
                            variant="ghost"
                            size="sm"
                            data-testid={`memory-action-forget-${item.id}`}
                            loading={busyKey === `forget:${item.id}`}
                            onClick={() => forget(item)}
                          >
                            {forgetAction.label}
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {footer}
    </div>
  );
}
