import type {
  FoodItem,
  FoodsSearchResponse,
  UnitConversionCreate,
  UnitConversionResponse,
  UserCorrectionRequest,
} from "../types/fitness";
import api from "./client";

export async function searchFoods(
  q: string,
  limit = 10,
): Promise<FoodsSearchResponse> {
  const res = await api.get<FoodsSearchResponse>("/fitness/foods/search", {
    params: { q, limit },
  });
  return res.data;
}

export async function saveUserFoodCorrection(
  payload: UserCorrectionRequest,
): Promise<FoodItem> {
  const res = await api.post<FoodItem>(
    "/fitness/foods/user-correction",
    payload,
  );
  return res.data;
}

export async function saveUnitConversion(
  payload: UnitConversionCreate,
): Promise<UnitConversionResponse> {
  const res = await api.post<UnitConversionResponse>(
    "/fitness/foods/unit-conversions",
    payload,
  );
  return res.data;
}
