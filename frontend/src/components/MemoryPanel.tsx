import { useMemo, useState, type FormEvent } from "react";
import { useUndoToast } from "../hooks/useMoneyActions";
import { useMemories } from "../hooks/useMemories";
import { MEMORY_GROUP_SPECS } from "../types/memories";
import type { Memory } from "../types/memories";
import { buildMemoryGroups } from "../lib/memoryGroups";
import { factHint, factSaveError } from "../lib/privateFacts";
import { revealPrivateFact } from "../api/memories";
import { useRevealedSecret } from "../hooks/useRevealedSecret";
import {
  Button,
  Card,
  Chip,
  Divider,
  Field,
  Heading,
  Input,
  SectionLabel,
  Text,
  Toggle,
  useConfirm,
} from "../ui";
import {
  ViewActionsProvider,
  ViewComponentHost,
  type ViewActions,
} from "../viewComponents";

const PANEL_HEADING_ID = "settings-memory-heading";

/**
 * One saved private fact (#543): its label with the value hidden, Show (#547),
 * Replace (a masked, write-only input) and Forget. Show reads the value on tap
 * through `useRevealedSecret`: one value app-wide, hidden again after 30 s, on
 * Hide, a tab switch or leaving the page. Replace's input is cleared as soon as
 * it is submitted.
 */
function PrivateFactRow({
  memory,
  onReplace,
  onForget,
}: {
  memory: Memory;
  onReplace: (value: string) => Promise<void>;
  onForget: () => Promise<void>;
}) {
  const info = memory.private;
  const label = info?.scope_label ?? "Private fact";
  const [replacing, setReplacing] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputId = `private-fact-${memory.id}`;
  const reveal = useRevealedSecret(`memory:${memory.id}`, () =>
    revealPrivateFact(memory.id),
  );
  const hint = factHint(info?.field);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const next = value.trim();
    if (!next) return;
    setBusy(true);
    setError(null);
    setValue("");
    try {
      await onReplace(next);
      setReplacing(false);
    } catch (failure) {
      setError(factSaveError(failure, info?.field));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="py-2" data-testid="private-fact">
      <div className="flex items-center justify-between gap-4">
        <Text variant="body-strong" as="p">
          {label} · {reveal.value ?? "hidden"}
        </Text>
        {replacing ? null : (
          <div className="flex gap-2">
            <Button
              variant="text"
              aria-label={`${reveal.shown ? "Hide" : "Show"} ${label}`}
              loading={reveal.loading}
              onClick={reveal.toggle}
            >
              {reveal.shown ? "Hide" : "Show"}
            </Button>
            <Button
              variant="text"
              aria-label={`Replace ${label}`}
              onClick={() => {
                reveal.hide();
                setReplacing(true);
              }}
            >
              Replace
            </Button>
            <Button
              variant="danger-text"
              aria-label={`Forget ${label}`}
              onClick={() => void onForget()}
            >
              Forget
            </Button>
          </div>
        )}
      </div>
      {reveal.value !== null && !replacing ? (
        <Text variant="muted" as="p">
          Hides in 30 s
        </Text>
      ) : null}
      {reveal.failed && !replacing ? (
        <Text role="alert" variant="muted" as="p">
          Couldn&apos;t show that. Try again.
        </Text>
      ) : null}
      {reveal.gone && !replacing ? (
        <Text role="status" variant="muted" as="p">
          Jarvis can&apos;t read this one any more. Replace it to save it again.
        </Text>
      ) : null}
      {replacing ? (
        <form className="mt-2 space-y-2" onSubmit={(e) => void submit(e)}>
          <Field
            label={`New ${label}`}
            htmlFor={inputId}
            hint={hint ? `As ${hint}.` : undefined}
            error={error}
          >
            <Input
              id={inputId}
              type="password"
              autoComplete="off"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={hint}
            />
          </Field>
          <div className="flex gap-2">
            <Button
              type="submit"
              size="sm"
              loading={busy}
              disabled={!value.trim()}
            >
              Save
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                setValue("");
                setError(null);
                setReplacing(false);
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
    </li>
  );
}

function countLabel(total: number): string {
  return `${total} ${total === 1 ? "thing" : "things"}`;
}

function forgetRowCopy(total: number): string {
  if (total === 1) return "Remove this fact. This can't be undone.";
  return `Remove all ${total} facts. This can't be undone.`;
}

/**
 * Settings → "What Jarvis knows" (#290).
 *
 * The conversation is the only way to add a fact; this panel is where facts are
 * reviewed, corrected, paused, and forgotten. The list itself is the registered
 * `memory.list` View Component, so Settings and the Pane cannot drift apart.
 * Settings has no Conversation trust spine, so the panel supplies a small local
 * adapter that runs the same REST writes the hidden capabilities call.
 */
export function MemoryPanel() {
  const {
    memories,
    total,
    enabled,
    loading,
    isError,
    refetch,
    update,
    forget,
    restore,
    replacePrivate,
    clearAll,
    setEnabled,
  } = useMemories();
  const confirm = useConfirm();
  const undoToast = useUndoToast();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const groups = useMemo(() => buildMemoryGroups(memories), [memories]);

  const privateFacts = useMemo(
    () =>
      memories.filter(
        (memory) =>
          memory.category === "private" && memory.status !== "forgotten",
      ),
    [memories],
  );

  const viewActions = useMemo<ViewActions>(
    () => ({
      approvePending: async () => undefined,
      rejectPending: async () => undefined,
      undoAction: async () => undefined,
      invokeAction: async (componentId, actionId, params) => {
        const memoryId =
          typeof params.memory_id === "string" ? params.memory_id : "";
        if (componentId !== "memory.list" || !memoryId) {
          return { status: "executed" };
        }
        if (actionId === "edit") {
          const text =
            typeof params.text === "string" ? params.text.trim() : "";
          if (!text) return { status: "executed" };
          const domain = MEMORY_GROUP_SPECS.find(
            (spec) => spec.key === params.domain,
          )?.key;
          await update(memoryId, domain ? { text, domain } : { text });
        } else if (actionId === "forget") {
          await forget(memoryId);
        }
        return { status: "executed" };
      },
    }),
    [update, forget],
  );

  async function toggleLearning() {
    setPending(true);
    setError(null);
    try {
      await setEnabled(!enabled);
    } catch {
      setError("Could not save that change. Please try again.");
    } finally {
      setPending(false);
    }
  }

  async function forgetEverything() {
    const confirmed = await confirm({
      title: "Forget everything?",
      message: `${countLabel(total)} will be removed. This can't be undone.`,
      confirmLabel: "Forget everything",
      tone: "danger",
    });
    if (!confirmed) return;
    setError(null);
    try {
      await clearAll();
    } catch {
      setError("Could not forget everything. Please try again.");
    }
  }

  if (loading) return null;

  if (isError) {
    return (
      <Card as="section" padding="lg" aria-labelledby={PANEL_HEADING_ID}>
        <SectionLabel>Memory</SectionLabel>
        <Heading id={PANEL_HEADING_ID} variant="section" className="mt-1">
          What Jarvis knows
        </Heading>
        <Text variant="muted" as="p" className="mt-1">
          Couldn't load what Jarvis knows. Check your connection and try again.
        </Text>
        <Button variant="text" className="mt-2" onClick={() => void refetch()}>
          Try again
        </Button>
      </Card>
    );
  }

  return (
    <Card as="section" padding="lg" aria-labelledby={PANEL_HEADING_ID}>
      <div className="flex items-start justify-between gap-4">
        <div>
          <SectionLabel>Memory</SectionLabel>
          <Heading id={PANEL_HEADING_ID} variant="section" className="mt-1">
            What Jarvis knows
          </Heading>
        </div>
        <Chip variant="neutral">{countLabel(total)}</Chip>
      </div>
      <Text variant="muted" as="p" className="mt-2">
        Facts and preferences Jarvis has picked up from what you tell it. You
        can edit or forget any of them.
      </Text>

      <Divider className="mt-4" />
      <div className="flex items-start justify-between gap-4 py-3">
        <div>
          <SectionLabel>Learning</SectionLabel>
          <Text variant="body-strong" as="p" className="mt-1">
            Let Jarvis remember things from our conversations
          </Text>
          <Text variant="muted" as="p" className="mt-1">
            When it's off, Jarvis stops adding new facts. What it already knows
            stays here until you forget it.
          </Text>
        </div>
        <Toggle
          checked={enabled}
          onChange={() => void toggleLearning()}
          disabled={pending}
          label="Let Jarvis remember things from our conversations"
        />
      </div>
      <Divider />

      {groups.length > 0 || privateFacts.length === 0 ? (
        <div className="mt-2">
          <ViewActionsProvider value={viewActions}>
            <ViewComponentHost
              form="workspace"
              componentId="memory.list"
              payload={{ groups, total, enabled }}
              onActionComplete={() => void refetch()}
            />
          </ViewActionsProvider>
        </div>
      ) : null}

      {privateFacts.length > 0 ? (
        <div className="mt-4" data-testid="private-facts">
          <SectionLabel>Private</SectionLabel>
          <Text variant="muted" as="p" className="mt-1">
            Details Jarvis uses to open your statements. Their values stay
            hidden until you tap Show.
          </Text>
          <ul className="mt-1 divide-y divide-border-subtle">
            {privateFacts.map((memory) => (
              <PrivateFactRow
                key={memory.id}
                memory={memory}
                onReplace={async (value) => {
                  const info = memory.private;
                  if (!info) return;
                  await replacePrivate({
                    field: info.field,
                    scope: info.scope,
                    value,
                  });
                }}
                onForget={async () => {
                  setError(null);
                  try {
                    await forget(memory.id);
                  } catch {
                    setError("Could not forget that. Please try again.");
                    return;
                  }
                  undoToast({
                    message: `${memory.private?.scope_label ?? "Private fact"} forgotten.`,
                    undo: async () => {
                      await restore(memory.id);
                    },
                  });
                }}
              />
            ))}
          </ul>
        </div>
      ) : null}

      {total > 0 && (
        <div className="mt-4 flex items-center justify-between gap-4 border-t border-border-subtle pt-4">
          <Text variant="label" as="p">
            {forgetRowCopy(total)}
          </Text>
          <Button variant="danger-text" onClick={() => void forgetEverything()}>
            Forget everything
          </Button>
        </div>
      )}

      {error ? (
        <Text role="alert" variant="muted" as="p" className="mt-2">
          {error}
        </Text>
      ) : null}
    </Card>
  );
}
