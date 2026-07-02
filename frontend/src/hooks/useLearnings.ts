import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  archiveLearning,
  createLearning,
  createLearningEvidence,
  getLearning,
  listLearnings,
  updateLearning,
} from "../api/learnings";
import type {
  Learning,
  LearningCreate,
  LearningDetail,
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/api";

const LIST_KEY = ["learnings", "active"] as const;

export function useLearnings() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const listQuery = useQuery({
    queryKey: LIST_KEY,
    queryFn: () => listLearnings("active"),
  });

  const effectiveSelectedId = useMemo(
    () => selectedId ?? listQuery.data?.[0]?.id ?? null,
    [selectedId, listQuery.data],
  );

  const detailQuery = useQuery({
    queryKey: ["learning", effectiveSelectedId],
    queryFn: () => getLearning(effectiveSelectedId as string),
    enabled: Boolean(effectiveSelectedId),
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: LIST_KEY });
    if (effectiveSelectedId) {
      await queryClient.invalidateQueries({
        queryKey: ["learning", effectiveSelectedId],
      });
    }
  };

  const create = useMutation({
    mutationFn: (payload: LearningCreate) => createLearning(payload),
    onSuccess: invalidate,
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: LearningPatch }) =>
      updateLearning(id, patch),
    onSuccess: invalidate,
  });

  const archive = useMutation({
    mutationFn: (id: string) => archiveLearning(id),
    onSuccess: invalidate,
  });

  const addEvidence = useMutation({
    mutationFn: ({
      learningId,
      payload,
    }: {
      learningId: string;
      payload: LearningEvidenceCreate;
    }) => createLearningEvidence(learningId, payload),
    onSuccess: invalidate,
  });

  return {
    learnings: (listQuery.data ?? []) as Learning[],
    selected: (detailQuery.data ?? null) as LearningDetail | null,
    selectedId: effectiveSelectedId,
    setSelectedId,
    loading: listQuery.isLoading,
    detailLoading: detailQuery.isLoading,
    detailError: detailQuery.isError,
    isError: listQuery.isError,
    create: create.mutateAsync,
    update: update.mutateAsync,
    archive: archive.mutateAsync,
    addEvidence: addEvidence.mutateAsync,
    refetch: listQuery.refetch,
    refetchDetail: detailQuery.refetch,
  };
}
