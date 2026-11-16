import { useState } from "react";
import { Button, Card, Field, Input, SectionLabel, Text } from "../../ui";
import { formatInr, minorToRupeeInput, parseRupeeInput } from "../../lib/money";
import type {
  FinanceSettings,
  FinanceSettingsUpdate,
} from "../../types/finance";

interface Props {
  settings: FinanceSettings;
  onSave(body: FinanceSettingsUpdate): Promise<void>;
}

/** The payday day and buffer floor behind Available. */
export function FinanceSettingsCard({ settings, onSave }: Props) {
  return (
    <SettingsForm
      key={`${settings.payday_day}:${settings.buffer_minor}:${settings.home_city ?? ""}`}
      settings={settings}
      onSave={onSave}
    />
  );
}

function SettingsForm({
  settings,
  onSave,
}: {
  settings: FinanceSettings;
  onSave(body: FinanceSettingsUpdate): Promise<void>;
}) {
  const [payday, setPayday] = useState(String(settings.payday_day));
  const [buffer, setBuffer] = useState(
    minorToRupeeInput(settings.buffer_minor),
  );
  const [homeCity, setHomeCity] = useState(settings.home_city ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function handleSave() {
    const paydayDay = Number(payday);
    const bufferMinor = parseRupeeInput(buffer);
    if (!Number.isInteger(paydayDay) || paydayDay < 1 || paydayDay > 31) {
      setError("Payday must be a day between 1 and 31.");
      return;
    }
    if (bufferMinor === null) {
      setError("Enter the buffer in rupees.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({
        payday_day: paydayDay,
        buffer_minor: bufferMinor,
        ...(homeCity.trim() !== (settings.home_city ?? "")
          ? { home_city: homeCity.trim() }
          : {}),
      });
      setSaved(true);
    } catch (err) {
      console.error("Money settings save failed", err);
      setError("Those settings didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card data-testid="finance-settings" padding="md">
      <div className="flex items-baseline justify-between gap-3">
        <SectionLabel>Settings</SectionLabel>
        <Text variant="dim">Buffer {formatInr(settings.buffer_minor)}</Text>
      </div>
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Field label="Payday day" htmlFor="finance-payday">
          <Input
            id="finance-payday"
            inputMode="numeric"
            value={payday}
            onChange={(event) => {
              setPayday(event.target.value);
              setSaved(false);
            }}
          />
        </Field>
        <Field label="Buffer (₹)" htmlFor="finance-buffer">
          <Input
            id="finance-buffer"
            inputMode="decimal"
            value={buffer}
            onChange={(event) => {
              setBuffer(event.target.value);
              setSaved(false);
            }}
          />
        </Field>
      </div>
      <Field label="Home city" htmlFor="finance-home-city" className="mt-2">
        <Input
          id="finance-home-city"
          value={homeCity}
          placeholder={settings.inferred_home_city ?? "Inferred from spending"}
          onChange={(event) => {
            setHomeCity(event.target.value);
            setSaved(false);
          }}
        />
      </Field>
      {error ? (
        <Text variant="muted" role="alert" tone="danger" className="mt-2">
          {error}
        </Text>
      ) : (
        <Text variant="dim" className="mt-2 block">
          {saved
            ? "Saved. Available uses the new window."
            : "Available runs from today to the next payday."}
        </Text>
      )}
      <Button
        size="sm"
        variant="ghost"
        className="mt-3"
        loading={saving}
        onClick={() => void handleSave()}
      >
        Save settings
      </Button>
    </Card>
  );
}
