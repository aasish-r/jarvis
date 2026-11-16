import { useState } from "react";
import { Button, Card, Field, Input, SectionLabel, Text } from "../../ui";
import { formatStatementDate } from "../../lib/money";
import type { FinanceCasState } from "../../types/finance";

interface Props {
  state: FinanceCasState;
  /** Saves (a string) or removes (null) the password. */
  onSave(password: string | null): Promise<void>;
}

/**
 * The CAS PDF password, stored once so monthly statements open by themselves.
 * Write-only: the server never returns it, so the card only knows whether one
 * is saved. A statement that is waiting for it (or that it did not open) says
 * so here; saving a password retries those statements.
 */
export function CasPasswordCard({ state, onSave }: Props) {
  const [editing, setEditing] = useState(false);
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [justSaved, setJustSaved] = useState(false);

  const day = formatStatementDate(state.cas_statement_date);
  const showForm =
    !state.cas_password_set || editing || state.cas_status === "wrong_password";

  async function save(value: string | null) {
    setSaving(true);
    setError(null);
    try {
      await onSave(value);
      setPassword("");
      setEditing(false);
      setJustSaved(value !== null);
    } catch (err) {
      console.error("CAS password save failed", err);
      setError("The password didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card data-testid="money-cas" padding="md">
      <SectionLabel>CAS statements</SectionLabel>
      <div className="mt-2 space-y-3">
        {state.cas_status === "needs_password" ? (
          <Text variant="muted" role="status" className="block">
            {`Your statement from ${day} is locked. Save its password to read your holdings.`}
          </Text>
        ) : state.cas_status === "wrong_password" ? (
          <Text variant="muted" role="alert" tone="danger" className="block">
            {`The saved password didn't open your statement from ${day}. Check it and save again.`}
          </Text>
        ) : state.cas_status === "unreadable" ? (
          <Text variant="muted" className="block">
            {`Jarvis couldn't read the holdings in your statement from ${day}.`}
          </Text>
        ) : state.cas_status === "ok" ? (
          <Text variant="muted" className="block">
            {`Holdings read from your statement of ${day}.`}
          </Text>
        ) : null}

        {showForm ? (
          <div className="space-y-2">
            <Field label="CAS password" htmlFor="finance-cas-password">
              <Input
                id="finance-cas-password"
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                  setJustSaved(false);
                }}
              />
            </Field>
            <Text variant="dim" className="block">
              For NSDL and CDSL statements it is your PAN in capitals.
            </Text>
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="ghost"
                loading={saving}
                disabled={!password.trim()}
                onClick={() => void save(password)}
              >
                Save password
              </Button>
              {editing ? (
                <Button
                  size="sm"
                  variant="text"
                  onClick={() => {
                    setEditing(false);
                    setPassword("");
                  }}
                >
                  Cancel
                </Button>
              ) : null}
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Text variant="body" data-testid="money-cas-saved">
              {justSaved ? "Saved" : "Password saved"}
            </Text>
            <div className="flex gap-2">
              <Button size="sm" variant="text" onClick={() => setEditing(true)}>
                Change
              </Button>
              <Button
                size="sm"
                variant="text"
                loading={saving}
                onClick={() => void save(null)}
              >
                Remove
              </Button>
            </div>
          </div>
        )}
        {error ? (
          <Text variant="muted" role="alert" tone="danger" className="block">
            {error}
          </Text>
        ) : null}
      </div>
    </Card>
  );
}
