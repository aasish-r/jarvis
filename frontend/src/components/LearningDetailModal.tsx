import { useMutation, useQuery } from "@tanstack/react-query";
import {
  archiveLearning,
  createLearningEvidence,
  getLearning,
  updateLearning,
} from "../api/learnings";
import { queryKeys } from "../lib/queryKeys";
import type { LearningEvidenceCreate, LearningPatch } from "../types/learnings";
import { Button, LoadingText, Modal, Text } from "../ui";
import { LearningDetailPanel } from "./LearningDetailPanel";

interface Props {
  learningId: string;
  onClose: () => void;
  /**
   * Fires after a learning write landed (edit, evidence, archive). The board
   * uses it to re-read the coach once the modal closes, so the learning card
   * follows the record it names.
   */
  onChanged?: () => void;
}

/**
 * A learning opened from another surface (the board's coach margin).
 *
 * The card over there is a summary, so this fetches the full record and hands
 * it to the one learning detail panel the Learnings page uses. Claiming the id
 * as the learnings detail query key means every learning write's server
 * `learnings` effect invalidates it, so this modal and the page behind it stay
 * in step without either wiring a refetch.
 */
export function LearningDetailModal({ learningId, onClose, onChanged }: Props) {
  const { data: learning, isError } = useQuery({
    queryKey: queryKeys.learnings.detail(learningId),
    queryFn: () => getLearning(learningId),
    retry: false,
  });

  const update = useMutation({
    mutationFn: (patch: LearningPatch) => updateLearning(learningId, patch),
  });
  const addEvidence = useMutation({
    mutationFn: (payload: LearningEvidenceCreate) =>
      createLearningEvidence(learningId, payload),
  });
  const archive = useMutation({
    mutationFn: () => archiveLearning(learningId),
  });

  /** The close after a write is the board's cue to re-read the coach. */
  async function writeThenReport(write: Promise<unknown>) {
    const result = await write;
    onChanged?.();
    return result;
  }

  async function handleArchive() {
    await writeThenReport(archive.mutateAsync());
    onClose();
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="lg"
      title="Learning"
      ariaLabel="Learning details"
    >
      {learning ? (
        <LearningDetailPanel
          key={learning.id}
          learning={learning}
          onAddEvidence={(payload) =>
            writeThenReport(addEvidence.mutateAsync(payload))
          }
          onUpdate={(patch) => writeThenReport(update.mutateAsync(patch))}
          onArchive={handleArchive}
        />
      ) : isError ? (
        <div className="space-y-3">
          <Text variant="body">
            Could not load this learning. It may have been archived.
          </Text>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      ) : (
        <LoadingText />
      )}
    </Modal>
  );
}
