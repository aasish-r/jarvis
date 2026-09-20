import { useState, type FormEvent } from "react";
import { todayLocalIso } from "../lib/dates";
import type {
  EvidencePolarity,
  LearningEvidenceCreate,
} from "../types/learnings";

function todayDate() {
  return todayLocalIso();
}

interface UseLearningEvidenceFormArgs {
  polarity: EvidencePolarity;
  onAddEvidence: (payload: LearningEvidenceCreate) => Promise<unknown>;
}

/**
 * The add-evidence form state machine for one polarity column.
 */
export function useLearningEvidenceForm({
  polarity,
  onAddEvidence,
}: UseLearningEvidenceFormArgs) {
  const [formOpen, setFormOpen] = useState(false);
  const [occurredOn, setOccurredOn] = useState(todayDate());
  const [summary, setSummary] = useState("");
  const [error, setError] = useState<string | null>(null);

  function changeOccurredOn(value: string) {
    setOccurredOn(value);
    setError(null);
  }

  function changeSummary(value: string) {
    setSummary(value);
    setError(null);
  }

  function toggleForm() {
    setFormOpen((open) => !open);
  }

  function cancelForm() {
    setFormOpen(false);
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedSummary = summary.trim();

    if (!occurredOn || !trimmedSummary) {
      setError("Add both a date and summary.");
      return;
    }

    setError(null);
    try {
      await onAddEvidence({
        occurred_on: occurredOn,
        polarity,
        summary: trimmedSummary,
        quote: null,
        input_source_id: null,
      });
      setSummary("");
      setOccurredOn(todayDate());
      setFormOpen(false);
    } catch {
      setError("Could not save evidence.");
    }
  }

  return {
    formOpen,
    occurredOn,
    summary,
    error,
    changeOccurredOn,
    changeSummary,
    toggleForm,
    cancelForm,
    handleSubmit,
  };
}
