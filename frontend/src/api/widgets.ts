import api from "./client";

export async function getWidgetData(
  widgetId: string,
): Promise<Record<string, unknown>> {
  const slug = widgetId.replace(/_/g, "-");
  const res = await api.get<Record<string, unknown>>(`/widgets/${slug}`);
  return res.data;
}
