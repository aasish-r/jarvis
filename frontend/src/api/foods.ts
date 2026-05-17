import type { FoodsSearchResponse } from "../types/api";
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
