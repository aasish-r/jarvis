import { useState } from "react";
import { WeightTrendChart } from "../components/WeightTrendChart";
import { useWeightSeries } from "../hooks/useWeightSeries";
import type { WeightPoint, WeightWindow } from "../types/fitness";
import type { ViewComponentProps } from "./registry";

export interface WeightTrendPayload extends Record<string, unknown> {
  window?: string;
  points?: WeightPoint[];
}

const WINDOW_VALUES: WeightWindow[] = ["30d", "90d", "1y"];

function coerceWindow(value: unknown): WeightWindow {
  return WINDOW_VALUES.find((window) => window === value) ?? "30d";
}

export function WeightTrendView({
  payload,
}: ViewComponentProps<WeightTrendPayload>) {
  const initialWindow = coerceWindow(payload.window);
  const [window, setWindow] = useState<WeightWindow>(initialWindow);
  const { data, isLoading } = useWeightSeries(window);
  const payloadPoints = payload.points ?? [];
  // Render the payload's points immediately (avoids a flash), then prefer the
  // freshly fetched series. A data-less reference still loads its own points,
  // so a second view.show call is never a dead link.
  const points =
    data?.points ?? (window === initialWindow ? payloadPoints : []);

  return (
    <div data-testid="weight-trend-view">
      <WeightTrendChart
        points={points}
        window={window}
        onWindowChange={setWindow}
        empty={!isLoading && points.length === 0}
        title="Weight trend"
        emptyText="No weight logged yet."
        className=""
      />
    </div>
  );
}
