import { useState } from "react";
import { useWeightSeries } from "../hooks/useWeightSeries";
import type { WeightWindow } from "../types/fitness";
import { WeightTrendChart } from "./WeightTrendChart";

export function WeightChart() {
  const [window, setWindow] = useState<WeightWindow>("30d");
  const { data, isLoading } = useWeightSeries(window);
  const points = data?.points ?? [];

  return (
    <WeightTrendChart
      points={points}
      window={window}
      onWindowChange={setWindow}
      empty={!isLoading && points.length === 0}
    />
  );
}
