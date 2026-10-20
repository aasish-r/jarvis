import { useState } from "react";
import {
  coachingApproveLabel,
  coachingDismissLabel,
  coachingReviewTitle,
  isCoachingType,
  suggestionTypeLabel,
} from "../lib/coachingBell";
import type { Suggestion } from "../types/api";
import { Button, Modal } from "../ui";
import { HealthSuggestionCard } from "./HealthSuggestionCard";
import { SuggestionDetails } from "./BellCard";

interface Props {
  suggestion: Suggestion;
  onClose: () => void;
  onApprove: () => Promise<void>;
  onDismiss: () => Promise<void>;
  onEdit: (bodyText: string) => Promise<void>;
}

export function SuggestionReviewModal({
  suggestion,
  onClose,
  onApprove,
  onDismiss,
  onEdit,
}: Props) {
  const [bodyText, setBodyText] = useState(suggestion.body_text);
  const [saving, setSaving] = useState(false);

  async function save() {
    if (!bodyText.trim() || bodyText === suggestion.body_text) return;
    setSaving(true);
    try {
      await onEdit(bodyText.trim());
    } finally {
      setSaving(false);
    }
  }

  const isHealth =
    suggestion.type === "physical_health_issue" ||
    suggestion.type === "mental_health_issue";
  const isCoaching = isCoachingType(suggestion.type);
  const approveLabel = coachingApproveLabel(suggestion.type);
  const dismissLabel = coachingDismissLabel(suggestion.type);
  const title = coachingReviewTitle(suggestion.type) ?? "Review suggestion";

  return (
    <Modal
      open
      onClose={onClose}
      eyebrow={`${suggestionTypeLabel(suggestion.type)}${
        suggestion.input_source_id ? " · from journal" : ""
      }`}
      title={title}
      size="lg"
      ariaLabel={`Review ${suggestion.type} suggestion`}
      footer={
        isHealth ? undefined : (
          <>
            <Button onClick={onApprove}>
              {approveLabel ? approveLabel : "✓ Approve"}
            </Button>
            <Button variant="ghost" onClick={onDismiss}>
              {dismissLabel ?? "Dismiss"}
            </Button>
            {!isCoaching && (
              <Button
                variant="text"
                className="ml-auto"
                disabled={
                  saving ||
                  !bodyText.trim() ||
                  bodyText === suggestion.body_text
                }
                loading={saving}
                onClick={save}
              >
                Save changes
              </Button>
            )}
          </>
        )
      }
    >
      {isHealth ? (
        <HealthSuggestionCard
          suggestion={suggestion}
          onDismiss={onDismiss}
          onConfirmed={onClose}
        />
      ) : isCoaching ? (
        // Coaching items carry structured data, not editable prose: show what
        // the coach said and what is at stake, then approve/dismiss.
        <p className="text-sm text-text-primary">{suggestion.body_text}</p>
      ) : (
        <>
          <label
            className="block text-label text-text-secondary"
            htmlFor="suggestion-summary"
          >
            What Jarvis understood
          </label>
          <textarea
            id="suggestion-summary"
            value={bodyText}
            onChange={(event) => setBodyText(event.target.value)}
            rows={3}
            className="mt-1 w-full resize-y rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary focus:border-border-focus focus:outline-none"
          />
          <div className="mt-4 rounded-md border border-border-subtle bg-bg-page p-3">
            <SuggestionDetails suggestion={suggestion} />
          </div>
        </>
      )}
    </Modal>
  );
}
