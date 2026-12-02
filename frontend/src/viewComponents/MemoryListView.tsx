import { useEffect, useRef, useState } from "react";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import { apiErrorOf } from "../api/errors";
import { EVERYWHERE_LIMIT, MEMORY_GROUP_SPECS } from "../types/memories";
import type { MemoryDomain, MemoryKind } from "../types/memories";
import {
  Button,
  Chip,
  EmptyState,
  Input,
  SectionLabel,
  Select,
  Text,
} from "../ui";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

export type MemoryGroupKey = MemoryDomain;
export type MemoryListViewKind = Exclude<MemoryKind, "private">;

const KIND_LABELS: Record<string, string> = {
  rule: "rule",
  lesson: "lesson",
  preference: "preference",
  fact: "fact",
};

export interface MemoryListViewItem {
  id: string;
  text: string;
  category: string;
  /** rule, lesson, preference or fact; a display label only. */
  kind?: string;
  /** Preformatted server-side ("You told me · 12 Oct"); rendered verbatim. */
  provenance: string;
  /** The owner's own words the memory came from, when known. */
  quote?: string | null;
  /** Preformatted server-side ("Tue 28 Oct, 10:00"); null when there is no schedule. */
  next: string | null;
}

export interface MemoryListViewGroup {
  // A domain; a Pane saved before #552 may carry an old key.
  key: string;
  label: string;
  used_when?: string;
  items: MemoryListViewItem[];
}

export interface MemoryListViewPayload extends Record<string, unknown> {
  groups: MemoryListViewGroup[];
  total: number;
  enabled: boolean;
  /** A memory to open and mark (the Conversation's "Saved under …" door). */
  focus_memory_id?: string | null;
  /** Changes on every open, so reopening the same memory scrolls to it again. */
  opened_at?: number | null;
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
  const { run, invoke, busyKey } = useViewActionInvoker(componentId, actions);
  const groups = payload.groups ?? [];
  const total =
    payload.total ??
    groups.reduce((count, group) => count + group.items.length, 0);
  const enabled = payload.enabled !== false;
  const focusId = payload.focus_memory_id ?? null;
  const focusRef = useRef<HTMLLIElement | null>(null);
  const openedAt = payload.opened_at ?? null;
  useEffect(() => {
    focusRef.current?.scrollIntoView?.({ block: "center" });
  }, [focusId, openedAt]);
  const canInvoke = Boolean(componentId && viewActions);
  const editAction = canInvoke ? actions?.edit : undefined;
  const forgetAction = canInvoke ? actions?.forget : undefined;
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [draftDomain, setDraftDomain] = useState<MemoryGroupKey>("everywhere");
  const [editError, setEditError] = useState<string | null>(null);
  // Local overlays so a Pane (which receives its payload from an earlier
  // assistant turn) reflects an edit/forget immediately, the way the
  // GuidelineListView keeps its own strictness state. A Workspace refetch
  // returns the same values, so the overlay never fights the server.
  const [textById, setTextById] = useState<Record<string, string>>({});
  const [domainById, setDomainById] = useState<Record<string, MemoryGroupKey>>(
    {},
  );
  const [forgottenIds, setForgottenIds] = useState<Record<string, boolean>>({});

  // Re-bucket by the (possibly just edited) domain so a saved move shows at once.
  // A Pane saved before #552 carries the old group keys (people_home, rhythms, …):
  // its items fall back to Looked up instead of vanishing.
  const known = new Set<string>(MEMORY_GROUP_SPECS.map((spec) => spec.key));
  const byKey = new Map<MemoryGroupKey, MemoryListViewItem[]>();
  for (const group of groups) {
    const groupKey: MemoryGroupKey = known.has(group.key)
      ? (group.key as MemoryGroupKey)
      : "looked_up";
    for (const item of group.items) {
      if (forgottenIds[item.id]) continue;
      const key = domainById[item.id] ?? groupKey;
      byKey.set(key, [...(byKey.get(key) ?? []), item]);
    }
  }
  const visibleGroups = MEMORY_GROUP_SPECS.filter(
    (spec) => (byKey.get(spec.key)?.length ?? 0) > 0,
  ).map((spec) => ({
    key: spec.key,
    label: spec.label,
    usedWhen: spec.usedWhen,
    items: byKey.get(spec.key) ?? [],
  }));
  const visibleTotal = visibleGroups.reduce(
    (count, group) => count + group.items.length,
    0,
  );

  function startEdit(item: MemoryListViewItem, domain: MemoryGroupKey) {
    setEditingId(item.id);
    setDraftDomain(domain);
    setEditError(null);
    setDraft(textById[item.id] ?? item.text);
  }

  function cancelEdit() {
    setEditingId(null);
    setDraft("");
    setEditError(null);
  }

  async function saveEdit(item: MemoryListViewItem, domain: MemoryGroupKey) {
    const text = draft.trim();
    if (!text) return;
    setEditError(null);
    const moved = draftDomain !== domain;
    const refusal = "Couldn't save that change. Try again.";
    // The row stays open on a refusal, with the server's own words (a full
    // Everywhere says which way out there is).
    let result;
    try {
      result = await invoke("edit", item.id, {
        memory_id: item.id,
        text,
        ...(moved ? { domain: draftDomain } : {}),
      });
    } catch (failure) {
      setEditError(apiErrorOf(failure).message || refusal);
      return;
    }
    if (!result || result.status === "pending") return;
    if (result.output?.saved === false) {
      setEditError(
        typeof result.message === "string" && result.message
          ? result.message
          : refusal,
      );
      return;
    }
    setTextById((prev) => ({ ...prev, [item.id]: text }));
    if (moved) setDomainById((prev) => ({ ...prev, [item.id]: draftDomain }));
    cancelEdit();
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
            <Text variant="label">
              {group.key === "everywhere"
                ? `${group.items.length} of ${EVERYWHERE_LIMIT}`
                : group.items.length}
            </Text>
          </div>
          <Text variant="label" as="p" className="mt-0.5">
            {group.usedWhen}
          </Text>
          <ul>
            {group.items.map((item) => {
              const isEditing = editingId === item.id;
              return (
                <li
                  key={item.id}
                  ref={item.id === focusId ? focusRef : undefined}
                  aria-current={item.id === focusId ? "true" : undefined}
                  className={`border-b border-border-subtle py-2.5 last:border-b-0 ${
                    item.id === focusId ? "bg-accent-gold-pale" : ""
                  }`}
                  data-testid={`memory-row-${item.id}`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      {isEditing ? (
                        <form
                          className="flex flex-wrap items-start gap-2"
                          onSubmit={(event) => {
                            event.preventDefault();
                            void saveEdit(item, group.key);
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
                          <Select
                            aria-label="Used when"
                            value={draftDomain}
                            data-testid={`memory-edit-domain-${item.id}`}
                            onChange={(event) =>
                              setDraftDomain(
                                event.target.value as MemoryGroupKey,
                              )
                            }
                          >
                            {MEMORY_GROUP_SPECS.map((spec) => (
                              <option key={spec.key} value={spec.key}>
                                {spec.label}
                              </option>
                            ))}
                          </Select>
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
                          {editError && (
                            <Text
                              role="alert"
                              variant="muted"
                              as="p"
                              className="w-full"
                            >
                              {editError}
                            </Text>
                          )}
                        </form>
                      ) : (
                        <>
                          <Text variant="body-strong" as="p">
                            {textById[item.id] ?? item.text}
                          </Text>
                          <div className="mt-1 flex flex-wrap items-center gap-2">
                            {item.kind && KIND_LABELS[item.kind] && (
                              <Chip variant="neutral" size="sm">
                                {KIND_LABELS[item.kind]}
                              </Chip>
                            )}
                            <Text variant="label">{item.provenance}</Text>
                            {item.next && (
                              <Chip variant="gold" size="sm">
                                Next: {item.next}
                              </Chip>
                            )}
                          </div>
                          {item.quote && (
                            <Text variant="muted" as="p" className="mt-1">
                              “{item.quote}”
                            </Text>
                          )}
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
                            onClick={() => startEdit(item, group.key)}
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
