import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  archiveLearning,
  createLearning,
  createLearningEvidence,
  getLearning,
  listLearnings,
  updateLearning,
} from "../api/learnings";
import { queryKeys } from "../lib/queryKeys";
import type {
  Learning,
  LearningCreate,
  LearningDetail,
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/learnings";

const LIST_KEY = queryKeys.learnings.active();

export function useLearnings() {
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
    queryKey: queryKeys.learnings.detail(effectiveSelectedId ?? undefined),
    queryFn: () => getLearning(effectiveSelectedId as string),
    enabled: Boolean(effectiveSelectedId),
  });

  const create = useMutation({
    mutationFn: (payload: LearningCreate) => createLearning(payload),
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: LearningPatch }) =>
      updateLearning(id, patch),
  });

  const archive = useMutation({
    mutationFn: (id: string) => archiveLearning(id),
  });

  const addEvidence = useMutation({
    mutationFn: ({
      learningId,
      payload,
    }: {
      learningId: string;
      payload: LearningEvidenceCreate;
    }) => createLearningEvidence(learningId, payload),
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
