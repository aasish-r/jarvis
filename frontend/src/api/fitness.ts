import type {
  CaptureRequest,
  CaptureResponse,
  DeficitSeries,
  DeficitWindow,
  FitnessDashboard,
  FitnessDaysResponse,
  FitnessLogUpdate,
  KcalSeries,
  KcalWindow,
  MealsResponse,
  MilestonesResponse,
  NutritionLogUpdate,
  NutritionLogWithIngredients,
  NutritionSkipCreate,
  PatchMealRequest,
  WeightLog,
  WeightSeries,
  WeightWindow,
  WorkoutHeatmapResponse,
} from "../types/fitness";
import api from "./client";

export async function postCapture(
  req: CaptureRequest,
): Promise<CaptureResponse> {
  const res = await api.post<CaptureResponse>("/fitness/capture", req);
  return res.data;
}

export async function getDashboard(date: string): Promise<FitnessDashboard> {
  const res = await api.get<FitnessDashboard>("/fitness/dashboard", {
    params: { date },
  });
  return res.data;
}

export async function getWeightSeries(
  window: WeightWindow,
): Promise<WeightSeries> {
  const res = await api.get<WeightSeries>("/fitness/weight", {
    params: { window },
  });
  return res.data;
}

export async function getKcalSeries(window: KcalWindow): Promise<KcalSeries> {
  const res = await api.get<KcalSeries>("/fitness/kcal", {
    params: { window },
  });
  return res.data;
}

export async function getDeficitSeries(
  window: DeficitWindow,
): Promise<DeficitSeries> {
  const res = await api.get<DeficitSeries>("/fitness/deficit", {
    params: { window },
  });
  return res.data;
}

export async function getHeatmap(weeks = 12): Promise<WorkoutHeatmapResponse> {
  const res = await api.get<WorkoutHeatmapResponse>(
    "/fitness/workouts/heatmap",
    {
      params: { weeks },
    },
  );
  return res.data;
}

export async function getFitnessDays(
  from: string,
  to: string,
): Promise<FitnessDaysResponse> {
  const res = await api.get<FitnessDaysResponse>("/fitness/days", {
    params: { from, to },
  });
  return res.data;
}

export async function getMeals(date: string): Promise<MealsResponse> {
  const res = await api.get<MealsResponse>("/fitness/meals", {
    params: { date },
  });
  return res.data;
}

export async function patchMeal(
  id: string,
  body: PatchMealRequest,
): Promise<NutritionLogWithIngredients> {
  const res = await api.patch<NutritionLogWithIngredients>(
    `/fitness/meals/${id}`,
    body,
  );
  return res.data;
}

export async function getMilestones(limit = 20): Promise<MilestonesResponse> {
  const res = await api.get<MilestonesResponse>("/fitness/milestones", {
    params: { limit },
  });
  return res.data;
}

export async function postWeight(body: {
  weight_kg: number;
  date: string;
  notes?: string;
}): Promise<WeightLog> {
  const res = await api.post<WeightLog>("/fitness/weight", body);
  return res.data;
}

export async function patchFitnessLog(
  id: string,
  body: FitnessLogUpdate,
): Promise<void> {
  await api.patch(`/fitness/logs/${id}`, body);
}

export async function deleteFitnessLog(id: string): Promise<void> {
  await api.delete(`/fitness/logs/${id}`);
}

export async function patchNutritionLog(
  id: string,
  body: NutritionLogUpdate,
): Promise<void> {
  await api.patch(`/nutrition/logs/${id}`, body);
}

export async function deleteNutritionLog(id: string): Promise<void> {
  await api.delete(`/nutrition/logs/${id}`);
}

export async function postNutritionSkip(
  body: NutritionSkipCreate,
): Promise<NutritionLogWithIngredients> {
  const res = await api.post<NutritionLogWithIngredients>(
    "/nutrition/skips",
    body,
  );
  return res.data;
}
