import { useState, type FormEvent } from "react";
import { Button, Field, InlineInput } from "../ui";
import { WeightTrendChart } from "../components/WeightTrendChart";
import { useWeightSeries } from "../hooks/useWeightSeries";
import type { WeightPoint, WeightWindow } from "../types/fitness";
import type { ViewComponentProps } from "./registry";
import { useViewActions } from "./ViewActionsContext";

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
  componentId,
  actions,
}: ViewComponentProps<WeightTrendPayload>) {
  const viewActions = useViewActions();
  const initialWindow = coerceWindow(payload.window);
  const [window, setWindow] = useState<WeightWindow>(initialWindow);
  const { data, isLoading, refetch } = useWeightSeries(window);
  const [weight, setWeight] = useState("");
  const [busy, setBusy] = useState(false);
  const [logged, setLogged] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logWeight = componentId && viewActions ? actions?.log_weight : undefined;
  const payloadPoints = payload.points ?? [];
  // Render the payload's points immediately (avoids a flash), then prefer the
  // freshly fetched series. A data-less reference still loads its own points,
  // so a second view.show call is never a dead link.
  const points =
    data?.points ?? (window === initialWindow ? payloadPoints : []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const weightKg = Number(weight);
    if (!viewActions || !componentId || !weightKg) return;
    setBusy(true);
    setError(null);
    try {
      const result = await viewActions.invokeAction(componentId, "log_weight", {
        weight_kg: weightKg,
      });
      if (result.status === "executed") {
        setLogged(true);
        setWeight("");
        await refetch();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not log weight.");
    } finally {
      setBusy(false);
    }
  }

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
      {logWeight && (
        <form
          className="mt-3 flex items-end gap-2"
          data-testid="weight-log-form"
          onSubmit={submit}
        >
          <Field
            label="Log today's weight (kg)"
            htmlFor="weight-log-input"
            className="w-40"
          >
            <InlineInput
              id="weight-log-input"
              type="number"
              min="1"
              step="any"
              inputMode="decimal"
              placeholder="kg"
              value={weight}
              onChange={(event) => {
                setWeight(event.target.value);
                setLogged(false);
              }}
            />
          </Field>
          <Button
            type="submit"
            size="sm"
            variant="ghost"
            loading={busy}
            disabled={!weight}
            data-testid="weight-log-submit"
          >
            {logged ? "Logged" : logWeight.label}
          </Button>
          {error && (
            <span role="alert" className="text-label text-accent-red">
              {error}
            </span>
          )}
        </form>
      )}
    </div>
  );
}
