import { useState } from "react";
import { Button, Card, Field, Input, SectionLabel, Text } from "../../ui";
import type {
  FinanceStatementIdentityUpdate,
  FinanceStatementState,
} from "../../types/finance";

interface Props {
  state: FinanceStatementState;
  /** Saves the typed parts, or clears the named ones (null). */
  onSaveIdentity(body: FinanceStatementIdentityUpdate): Promise<void>;
  /** Saves (a string) or removes (null) one card's own statement password. */
  onSavePassword(accountId: string, password: string | null): Promise<void>;
}

type TextKey = "first_name" | "last_name" | "date_of_birth" | "pan" | "mobile";

const FIELDS: {
  key: TextKey;
  label: string;
  setKey:
    | "first_name_set"
    | "last_name_set"
    | "date_of_birth_set"
    | "pan_set"
    | "mobile_set";
  type?: "date";
}[] = [
  { key: "first_name", label: "First name", setKey: "first_name_set" },
  { key: "last_name", label: "Last name", setKey: "last_name_set" },
  {
    key: "date_of_birth",
    label: "Date of birth",
    setKey: "date_of_birth_set",
    type: "date",
  },
  { key: "pan", label: "PAN", setKey: "pan_set" },
  { key: "mobile", label: "Registered mobile", setKey: "mobile_set" },
];

/**
 * The Statement identity: the details card statement passwords are built from
 * (first four letters of your name plus day and month of birth, the card's last
 * digits, your PAN). You type them here and nowhere else. They are encrypted on
 * save and never shown again: a field only says whether it is saved. Jarvis tries
 * the known patterns for each bank on its own; only when none opens a card's
 * statement does that card ask for its password, below.
 */
export function StatementIdentityCard({
  state,
  onSaveIdentity,
  onSavePassword,
}: Props) {
  const [values, setValues] = useState<Record<TextKey, string>>({
    first_name: "",
    last_name: "",
    date_of_birth: "",
    pan: "",
    mobile: "",
  });
  const [cards, setCards] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const typed =
    FIELDS.some((field) => values[field.key].trim() !== "") ||
    cards.trim() !== "";

  async function save() {
    const body: FinanceStatementIdentityUpdate = {};
    for (const field of FIELDS) {
      const value = values[field.key].trim();
      if (value) body[field.key] = value;
    }
    if (cards.trim()) {
      body.card_last4s = cards
        .split(/[\s,]+/)
        .map((item) => item.trim())
        .filter(Boolean);
    }
    setSaving(true);
    setError(null);
    try {
      await onSaveIdentity(body);
      setValues({
        first_name: "",
        last_name: "",
        date_of_birth: "",
        pan: "",
        mobile: "",
      });
      setCards("");
    } catch (err) {
      console.error("Statement identity save failed", err);
      setError(
        "That didn't save. Check the PAN (ABCDE1234F), the date and the card digits.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function clear(key: TextKey | "card_last4s") {
    setSaving(true);
    setError(null);
    try {
      await onSaveIdentity({ [key]: null });
    } catch (err) {
      console.error("Statement identity clear failed", err);
      setError("That didn't clear. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card data-testid="money-statement-identity" padding="md">
      <SectionLabel>Card statements</SectionLabel>
      <Text variant="muted" className="mt-2 block">
        Enter these yourself. They unlock your HDFC and ICICI card statement
        PDFs and your lenders' loan reports so Jarvis can read fees, cashback,
        reward points and what you owe. The registered mobile is optional; some
        lenders lock their PDF with it. They are
        encrypted when saved, never shown again and never shared with the
        assistant.
      </Text>

      <div className="mt-3 space-y-3">
        {FIELDS.map((field) => {
          const isSet = state.identity[field.setKey];
          const id = `finance-statement-${field.key}`;
          return (
            <div key={field.key} className="space-y-1">
              <Field label={field.label} htmlFor={id}>
                <Input
                  id={id}
                  type={field.type ?? "text"}
                  autoComplete="off"
                  placeholder={isSet ? "Saved" : ""}
                  value={values[field.key]}
                  onChange={(event) =>
                    setValues({ ...values, [field.key]: event.target.value })
                  }
                />
              </Field>
              {isSet ? (
                <Button
                  size="sm"
                  variant="text"
                  aria-label={`Remove ${field.label}`}
                  onClick={() => void clear(field.key)}
                >
                  Remove saved {field.label.toLowerCase()}
                </Button>
              ) : null}
            </div>
          );
        })}
        <div className="space-y-1">
          <Field
            label="Card last 4 digits (optional)"
            htmlFor="finance-statement-card-last4s"
          >
            <Input
              id="finance-statement-card-last4s"
              autoComplete="off"
              placeholder={
                state.identity.card_last4s_set ? "Saved" : "1234, 5678"
              }
              value={cards}
              onChange={(event) => setCards(event.target.value)}
            />
          </Field>
          {state.identity.card_last4s_set ? (
            <Button
              size="sm"
              variant="text"
              aria-label="Remove card digits"
              onClick={() => void clear("card_last4s")}
            >
              Remove saved card digits
            </Button>
          ) : null}
        </div>
        <Button
          size="sm"
          variant="ghost"
          loading={saving}
          disabled={!typed}
          aria-label="Save statement identity"
          onClick={() => void save()}
        >
          Save
        </Button>
        {error ? (
          <Text variant="muted" role="alert" tone="danger" className="block">
            {error}
          </Text>
        ) : null}
      </div>

      {state.questions.length > 0 ? (
        <div className="mt-4 space-y-4" data-testid="money-statement-questions">
          {state.questions.map((question) => (
            <CardPasswordRow
              key={question.account_id}
              accountId={question.account_id}
              name={question.account_name}
              wrong={question.status === "wrong_password"}
              onSave={onSavePassword}
            />
          ))}
        </div>
      ) : null}
    </Card>
  );
}

function CardPasswordRow({
  accountId,
  name,
  wrong,
  onSave,
}: {
  accountId: string;
  name: string;
  wrong: boolean;
  onSave(accountId: string, password: string | null): Promise<void>;
}) {
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputId = `finance-statement-password-${accountId}`;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await onSave(accountId, password);
      setPassword("");
    } catch (err) {
      console.error("Card statement password save failed", err);
      setError("The password didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      data-testid={`money-statement-question-${accountId}`}
      className="space-y-2"
    >
      <Text
        variant="muted"
        role={wrong ? "alert" : "status"}
        tone={wrong ? "danger" : undefined}
        className="block"
      >
        {wrong
          ? `The saved password didn't open the ${name} statement. Check it and save again.`
          : `The ${name} statement is locked and none of the usual passwords opened it. What is its password?`}
      </Text>
      <Field label={`${name} statement password`} htmlFor={inputId}>
        <Input
          id={inputId}
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
      </Field>
      <Button
        size="sm"
        variant="ghost"
        loading={saving}
        disabled={!password.trim()}
        aria-label={`Save ${name} statement password`}
        onClick={() => void save()}
      >
        Save password
      </Button>
      {error ? (
        <Text variant="muted" role="alert" tone="danger" className="block">
          {error}
        </Text>
      ) : null}
    </div>
  );
}
