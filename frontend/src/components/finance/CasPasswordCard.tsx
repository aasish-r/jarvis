import { useState } from "react";
import { Button, Card, Field, Input, SectionLabel, Text } from "../../ui";
import { formatStatementDate } from "../../lib/money";
import type {
  FinanceCasScope,
  FinanceCasScopeState,
  FinanceCasState,
} from "../../types/finance";

interface Props {
  state: FinanceCasState;
  /** Saves (a string) or removes (null) one scope's password. */
  onSave(scope: FinanceCasScope, password: string | null): Promise<void>;
}

const SCOPES: {
  scope: FinanceCasScope;
  label: string;
  hint: string;
}[] = [
  {
    scope: "depository",
    label: "NSDL/CDSL password",
    hint: "Usually your PAN in capitals.",
  },
  {
    scope: "rta",
    label: "CAMS/KFintech password",
    hint: "The password you chose when you asked for the statement.",
  },
];

/**
 * The CAS PDF passwords, stored once so monthly statements open by themselves:
 * one for depository statements (NSDL/CDSL), one for registrar statements
 * (CAMS/KFintech). Write-only: the server never returns them, so each row only
 * knows whether one is saved. A statement that is waiting for its password (or
 * that the saved one did not open) says so on its row; saving retries it.
 */
export function CasPasswordCard({ state, onSave }: Props) {
  return (
    <Card data-testid="money-cas" padding="md">
      <SectionLabel>CAS statements</SectionLabel>
      <div className="mt-2 space-y-4">
        {SCOPES.map((entry) => (
          <CasScopeRow
            key={entry.scope}
            {...entry}
            state={state[entry.scope]}
            onSave={(password) => onSave(entry.scope, password)}
          />
        ))}
      </div>
    </Card>
  );
}

function CasScopeRow({
  scope,
  label,
  hint,
  state,
  onSave,
}: {
  scope: FinanceCasScope;
  label: string;
  hint: string;
  state: FinanceCasScopeState;
  onSave(password: string | null): Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [justSaved, setJustSaved] = useState(false);

  const day = formatStatementDate(state.statement_date);
  const showForm =
    !state.password_set || editing || state.status === "wrong_password";
  const inputId = `finance-cas-password-${scope}`;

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
    <div data-testid={`money-cas-${scope}`} className="space-y-2">
      {state.status === "needs_password" ? (
        <Text variant="muted" role="status" className="block">
          {`Your statement from ${day} is locked. Save its password to read your holdings.`}
        </Text>
      ) : state.status === "wrong_password" ? (
        <Text variant="muted" role="alert" tone="danger" className="block">
          {`The saved password didn't open your statement from ${day}. Check it and save again.`}
        </Text>
      ) : state.status === "unreadable" ? (
        <Text variant="muted" className="block">
          {`Jarvis couldn't read the holdings in your statement from ${day}.`}
        </Text>
      ) : state.status === "ok" ? (
        <Text variant="muted" className="block">
          {`Holdings read from your statement of ${day}.`}
        </Text>
      ) : null}

      {showForm ? (
        <div className="space-y-2">
          <Field label={label} htmlFor={inputId}>
            <Input
              id={inputId}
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
            {hint}
          </Text>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="ghost"
              loading={saving}
              disabled={!password.trim()}
              aria-label={`Save ${label}`}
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
          <Text variant="body" data-testid={`money-cas-${scope}-saved`}>
            {justSaved ? "Saved" : `${label} saved`}
          </Text>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="text"
              aria-label={`Change ${label}`}
              onClick={() => setEditing(true)}
            >
              Change
            </Button>
            <Button
              size="sm"
              variant="text"
              loading={saving}
              aria-label={`Remove ${label}`}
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
  );
}
