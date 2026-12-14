import { useState } from "react";
import { useWeightSeries } from "../../hooks/useWeightSeries";
import type { WeightWindow } from "../../types/fitness";
import type {
  HealthCardChart,
  HealthCardData,
  HealthChartPoint,
} from "../../types/healthPage";
import { Button, Modal, Text } from "../../ui";
import { HealthCardChartView } from "./HealthCardChart";

const WINDOWS: { value: WeightWindow; label: string }[] = [
  { value: "30d", label: "30 days" },
  { value: "90d", label: "90 days" },
  { value: "1y", label: "1 year" },
];

/**
 * A card chart, large (#576). Opens from a click or Enter on the card's chart;
 * Escape closes it. Weight reads a longer history, so it gets the 30 days / 90
 * days / 1 year control; the other cards' data is only ever as long as the card
 * shows, so they have none. It states the target, the goal pace and what the
 * line is, and arrow keys read one day at a time.
 */
export function HealthChartDialog({
  card,
  day,
  onClose,
}: {
  card: HealthCardData;
  /** The picked day (ISO); the large chart marks it like the card does. */
  day?: string;
  onClose: () => void;
}) {
  const chart = card.chart as HealthCardChart;
  const isWeight = card.kind === "weight";
  const [window, setWindow] = useState<WeightWindow>("30d");
  const series = useWeightSeries(window);

  const points: HealthChartPoint[] =
    isWeight && series.data
      ? series.data.points.map((p) => ({
          x: p.date,
          y: p.weight_kg,
          row: null,
          col: null,
          highlight: false,
          ma7: p.ma7,
        }))
      : chart.points;
  const shown: HealthCardChart = {
    ...chart,
    points,
    range_label: isWeight
      ? (WINDOWS.find((w) => w.value === window)?.label ?? chart.range_label)
      : chart.range_label,
  };

  const goal = card.goal;
  const pace =
    goal?.pace === "on"
      ? "On pace"
      : goal?.pace === "behind"
        ? "Behind pace"
        : null;

  return (
    <Modal open onClose={onClose} title={card.title} size="xl">
      <div className="space-y-3">
        {card.value ? (
          <Text variant="body" tone="secondary">
            {card.value}
          </Text>
        ) : null}
        {isWeight ? (
          <div role="group" aria-label="Range" className="flex flex-wrap gap-2">
            {WINDOWS.map((w) => (
              <Button
                key={w.value}
                size="sm"
                variant={window === w.value ? "secondary" : "ghost"}
                aria-pressed={window === w.value}
                onClick={() => setWindow(w.value)}
              >
                {w.label}
              </Button>
            ))}
          </div>
        ) : null}
        <HealthCardChartView
          chart={shown}
          title={card.title}
          day={day}
          large
          hideRangeLabel={isWeight}
        />
        <ul className="space-y-1 text-body-sm text-text-muted">
          {shown.form === "line" ? (
            <li>Dots are daily readings; the line is the 7-day average.</li>
          ) : null}
          {goal ? (
            <li data-testid="goal-pace">
              {goal.name}
              {goal.progress ? `: ${goal.progress}` : ""}
              {pace ? `, ${pace.toLowerCase()}` : ""}
            </li>
          ) : null}
        </ul>
      </div>
    </Modal>
  );
}
