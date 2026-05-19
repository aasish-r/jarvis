import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  deleteFitnessLog,
  deleteNutritionLog,
  patchFitnessLog,
  patchMeal,
  patchNutritionLog,
  postNutritionSkip,
} from "../api/fitness";
import type {
  FitnessLogUpdate,
  NutritionLogUpdate,
  NutritionSkipCreate,
  PatchMealRequest,
} from "../types/api";

function useInvalidateFitness() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["fitness"] });
  };
}

export function usePatchFitnessLog() {
  const invalidate = useInvalidateFitness();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FitnessLogUpdate }) =>
      patchFitnessLog(id, body),
    onSettled: invalidate,
  });
}

export function useDeleteFitnessLog() {
  const invalidate = useInvalidateFitness();
  return useMutation({
    mutationFn: (id: string) => deleteFitnessLog(id),
    onSettled: invalidate,
  });
}

export function usePatchNutritionLog() {
  const invalidate = useInvalidateFitness();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: NutritionLogUpdate }) =>
      patchNutritionLog(id, body),
    onSettled: invalidate,
  });
}

export function useDeleteNutritionLog() {
  const invalidate = useInvalidateFitness();
  return useMutation({
    mutationFn: (id: string) => deleteNutritionLog(id),
    onSettled: invalidate,
  });
}

export function useCreateNutritionSkip() {
  const invalidate = useInvalidateFitness();
  return useMutation({
    mutationFn: (body: NutritionSkipCreate) => postNutritionSkip(body),
    onSettled: invalidate,
  });
}

export function usePatchMeal() {
  const invalidate = useInvalidateFitness();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: PatchMealRequest }) =>
      patchMeal(id, body),
    onSettled: invalidate,
  });
}
