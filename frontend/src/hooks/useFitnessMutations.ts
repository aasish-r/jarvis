import { useMutation } from "@tanstack/react-query";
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
} from "../types/fitness";

export function usePatchFitnessLog() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FitnessLogUpdate }) =>
      patchFitnessLog(id, body),
  });
}

export function useDeleteFitnessLog() {
  return useMutation({
    mutationFn: (id: string) => deleteFitnessLog(id),
  });
}

export function usePatchNutritionLog() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: NutritionLogUpdate }) =>
      patchNutritionLog(id, body),
  });
}

export function useDeleteNutritionLog() {
  return useMutation({
    mutationFn: (id: string) => deleteNutritionLog(id),
  });
}

export function useCreateNutritionSkip() {
  return useMutation({
    mutationFn: (body: NutritionSkipCreate) => postNutritionSkip(body),
  });
}

export function usePatchMeal() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: PatchMealRequest }) =>
      patchMeal(id, body),
  });
}
