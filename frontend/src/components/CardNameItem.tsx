import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useUpdateAccount } from "../hooks/useFinance";
import { applyEffects } from "../lib/effects";
import { suggestionTypeLabel } from "../lib/coachingBell";
import type { Suggestion } from "../types/api";
import { Button, Input, SectionLabel, Text } from "../ui";

interface Props {
  suggestion: Suggestion;
  onDismiss: (id: string) => Promise<unknown> | unknown;
}

/**
 * A `card_name` bell item (#563): "What do you call HDFC Bank Credit Card
 * ••6148?", answered where it sits with a name. Never opens a chat.
 */
export function CardNameItem({ suggestion, onDismiss }: Props) {
  const accountId = String(suggestion.parsed_data["account_id"] ?? "");
  const queryClient = useQueryClient();
  const update = useUpdateAccount();
  const [name, setName] = useState("");
  const [failed, setFailed] = useState(false);
  const trimmed = name.trim();

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!trimmed || update.isPending) return;
    setFailed(false);
    try {
      await update.mutateAsync({ id: accountId, body: { name: trimmed } });
      await applyEffects(queryClient, [
        { resource: "suggestions" },
        { resource: "finance" },
      ]);
    } catch {
      setFailed(true);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="px-4 py-3 border-b border-border-subtle space-y-2"
    >
      <SectionLabel as="span" className="font-sans">
        {suggestionTypeLabel(suggestion.type)}
      </SectionLabel>
      <Text as="p" variant="body">
        {suggestion.body_text}
      </Text>
      {failed && (
        <Text as="p" variant="muted" role="status">
          That didn't save. Try again.
        </Text>
      )}
      <div className="flex gap-2">
        <Input
          aria-label="Card name"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <Button
          type="submit"
          size="sm"
          loading={update.isPending}
          disabled={!trimmed}
        >
          Save
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() => void onDismiss(suggestion.id)}
        >
          Dismiss
        </Button>
      </div>
    </form>
  );
}
