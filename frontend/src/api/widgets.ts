import type { WidgetData } from "../types/api";
import api from "./client";

export async function getWidgetData(widgetId: string): Promise<WidgetData> {
  const res = await api.get<WidgetData>(`/widgets/${widgetId}`);
  return res.data;
}
