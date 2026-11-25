import { useState, type FormEvent } from "react";
import { useStatementUnlock } from "../hooks/useStatementUnlock";
import type {
  StatementUnlockData,
  StatementUnlockFactData,
  StatementUnlockPasswordData,
  TriedFormat,
  UnlockFactField,
} from "../types/finance";
import type { PrivateField } from "../types/memories";
import { revealTriedFormat } from "../api/statementUnlock";
import { useRevealedSecret } from "../hooks/useRevealedSecret";
import { factHint, factSaveError } from "../lib/privateFacts";
import type { Suggestion } from "../types/api";
import {
  Button,
  ExternalLink,
  Input,
  SectionLabel,
  Text,
  useToast,
} from "../ui";

const FIELD_LABELS: Record<PrivateField, string> = {
  first_name: "your first name",
  last_name: "your last name",
  date_of_birth: "your date of birth",
  pan: "your PAN",
  mobile: "your registered mobile",
  card_last4: "your card's last 4 digits",
  customer_id: "your customer ID",
  statement_password: "your statement password", // pragma: allowlist secret
};

function fieldLabel(field: PrivateField): string {
  return FIELD_LABELS[field];
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Never a value: only the status of a failed save is reported. */
function failureMessage(): string {
  return "That didn't save. Try again.";
}

/** How to type it, for the expected shape and nothing else. */
function hintText(field: PrivateField): string | undefined {
  const hint = factHint(field);
  return hint ? `As ${hint}` : undefined;
}

const SECRET_INPUT = {
  type: "password",
  autoComplete: "off",
  autoCorrect: "off",
  autoCapitalize: "off",
  spellCheck: false,
} as const;

interface Props {
  suggestion: Suggestion;
}

/**
 * A `statement_unlock` bell item, answered where it sits (#543): never Money
 * settings, never a chat. Inputs are masked, and cleared after every submit.
 */
export function StatementUnlockItem({ suggestion }: Props) {
  const data = suggestion.parsed_data as unknown as StatementUnlockData;
  return (
    <div className="px-4 py-3 border-b border-border-subtle">
      <SectionLabel as="span" className="font-sans">
        Statement
      </SectionLabel>
      {data.need === "fact" ? (
        <FactNeed data={data} />
      ) : (
        <PasswordNeed data={data} />
      )}
    </div>
  );
}

function statementNames(statements: StatementUnlockData["statements"]): string {
  const names = [...new Set(statements.map((s) => s.name))];
  return names.join(", ");
}

function FactNeed({ data }: { data: StatementUnlockFactData }) {
  const { saveFact } = useStatementUnlock();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const label = capitalise(data.label || fieldLabel(data.field));
  const names = statementNames(data.statements);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!value || busy) return;
    const sent = value;
    setValue("");
    setBusy(true);
    setNote(null);
    try {
      const result = await saveFact({
        field: data.field,
        scope: data.scope,
        value: sent,
      });
      if (result.opened === 0 && result.still_waiting > 0) {
        setNote("Saved, but the statement still didn't open.");
      } else {
        setReading(true);
      }
    } catch (error) {
      setNote(factSaveError(error, data.field));
    } finally {
      setBusy(false);
    }
  }

  if (reading) return <ReadingNote />;

  return (
    <form onSubmit={submit} className="mt-1 space-y-2">
      <Text as="p" variant="body">
        {label}:{" "}
        {names ? `${names} opens with it` : "a statement opens with it"}
      </Text>
      {(note || data.still_locked) && (
        <Text as="p" variant="muted" role="status">
          {note ?? "The statement still didn't open."}
        </Text>
      )}
      <div className="flex gap-2">
        <Input
          {...SECRET_INPUT}
          aria-label={label}
          placeholder={hintText(data.field)}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <Button type="submit" size="sm" loading={busy} disabled={!value}>
          Save
        </Button>
      </div>
    </form>
  );
}

function ReadingNote() {
  return (
    <Text as="p" variant="muted" role="status" className="mt-1">
      Reading the statement…
    </Text>
  );
}

/** The scope a replaced fact is saved under, from the item's own target. */
function scopeFor(
  field: UnlockFactField,
  data: StatementUnlockPasswordData,
): string | null {
  if (field === "card_last4") return data.account_id;
  // The institution, as the resolver matches it; `issuer` ("hdfc") is display only.
  if (field === "customer_id") return data.institution || null;
  return null;
}

function FormatExplanation({
  tried,
  target,
}: {
  tried: TriedFormat[];
  target: StatementUnlockPasswordData;
}) {
  return (
    <>
      {tried.map((format) => (
        <TriedLine key={format.format_id} format={format} target={target} />
      ))}
    </>
  );
}

/** One tried format, its password shown on tap (#547); the value stays here. */
function TriedLine({
  format,
  target,
}: {
  format: TriedFormat;
  target: StatementUnlockPasswordData;
}) {
  const scope = target.account_id
    ? { account_id: target.account_id }
    : { cas_scope: target.cas_scope! };
  const key = `tried:${target.account_id ?? target.cas_scope}:${format.format_id}`;
  const reveal = useRevealedSecret(key, () =>
    revealTriedFormat({ ...scope, format_id: format.format_id }),
  );
  const value = reveal.value?.value ?? null;
  // Null with no missing fact: what is absent is context (a card's last 4, a loan number).
  const unbuildable = reveal.value !== null && value === null;
  const missing = unbuildable ? reveal.value!.missing : [];
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between gap-2">
        <Text as="p" variant="muted">
          Jarvis tried: {format.label}
          {value !== null ? ` → ${value}` : "."}
          {format.source_url && (
            <>
              {" "}
              <ExternalLink href={format.source_url}>Source</ExternalLink>
            </>
          )}
        </Text>
        <Button
          type="button"
          variant="text"
          size="sm"
          loading={reveal.loading}
          aria-label={`${reveal.shown ? "Hide" : "Show"} what Jarvis tried for ${format.label}`}
          onClick={reveal.toggle}
        >
          {reveal.shown ? "Hide" : "Show"}
        </Button>
      </div>
      {value !== null && (
        <Text as="p" variant="muted">
          Hides in 30 s
        </Text>
      )}
      {unbuildable && (
        <Text as="p" variant="muted" role="status">
          {missing.length > 0
            ? `Can't build this now: Jarvis no longer has ${missing.map((f) => fieldLabel(f)).join(", ")}`
            : "Can't build this now: Jarvis is missing a detail from the statement itself."}
        </Text>
      )}
      {reveal.failed && (
        <Text as="p" variant="muted" role="status">
          Couldn't show that. Try again.
        </Text>
      )}
      {reveal.gone && (
        <Text as="p" variant="muted" role="status">
          Jarvis can't rebuild this format any more.
        </Text>
      )}
      {format.fields_used.length > 0 && (
        <Text as="p" variant="muted">
          Facts used: {format.fields_used.map((f) => fieldLabel(f)).join(", ")}
        </Text>
      )}
    </div>
  );
}

function PasswordNeed({ data }: { data: StatementUnlockPasswordData }) {
  const { sendPassword, saveFact, undoCorrection } = useStatementUnlock();
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [factField, setFactField] = useState<UnlockFactField | null>(null);
  const [factValue, setFactValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const tried = data.tried;
  const replaceable = [
    ...new Set(
      tried
        .flatMap((t) => t.fields_used)
        .filter((f) => f !== "statement_password"),
    ),
  ] as UnlockFactField[];

  async function submitPassword(event: FormEvent) {
    event.preventDefault();
    if (!password || busy) return;
    const sent = password;
    setPassword("");
    setBusy(true);
    setNote(null);
    try {
      const body = data.account_id
        ? { account_id: data.account_id, password: sent }
        : { cas_scope: data.cas_scope!, password: sent };
      const result = await sendPassword(body);
      if (result.corrected_fact) {
        const { memory_id, label } = result.corrected_fact;
        toast({
          message: `Updated ${label}`,
          actionLabel: "Undo",
          onAction: () => void undoCorrection(memory_id),
        });
      }
      if (result.opened === 0) {
        setNote("That didn't open the statement.");
      } else {
        setReading(true);
      }
    } catch {
      setNote(failureMessage());
    } finally {
      setBusy(false);
    }
  }

  async function submitFact(event: FormEvent) {
    event.preventDefault();
    if (!factField || !factValue || busy) return;
    const sent = factValue;
    setFactValue("");
    setBusy(true);
    setNote(null);
    try {
      const result = await saveFact({
        field: factField,
        scope: scopeFor(factField, data),
        value: sent,
      });
      if (result.opened === 0) {
        setNote("Saved, but the statement still didn't open.");
      } else {
        setReading(true);
      }
    } catch (error) {
      setNote(factSaveError(error, factField));
    } finally {
      setBusy(false);
    }
  }

  if (reading) return <ReadingNote />;

  return (
    <div className="mt-1 space-y-2">
      <Text as="p" variant="body">
        {data.account_name} still didn't open.
      </Text>
      <FormatExplanation tried={tried} target={data} />
      {note && (
        <Text as="p" variant="muted" role="status">
          {note}
        </Text>
      )}
      {replaceable.length > 0 && (
        <div className="space-y-2">
          <Text as="p" variant="label">
            Replace one of those facts
          </Text>
          <div className="flex flex-wrap gap-2">
            {replaceable.map((field) => (
              <Button
                key={field}
                type="button"
                size="sm"
                variant={factField === field ? "gold-outline" : "ghost"}
                onClick={() => {
                  setFactField(field);
                  setFactValue("");
                }}
              >
                {capitalise(fieldLabel(field))}
              </Button>
            ))}
          </div>
          {factField && (
            <form onSubmit={submitFact} className="flex gap-2">
              <Input
                {...SECRET_INPUT}
                aria-label={`New ${fieldLabel(factField)}`}
                placeholder={hintText(factField)}
                value={factValue}
                onChange={(e) => setFactValue(e.target.value)}
              />
              <Button
                type="submit"
                size="sm"
                loading={busy}
                disabled={!factValue}
              >
                Save fact
              </Button>
            </form>
          )}
        </div>
      )}
      <form onSubmit={submitPassword} className="space-y-2">
        <Text as="p" variant="label">
          Or type the password
        </Text>
        <div className="flex gap-2">
          <Input
            {...SECRET_INPUT}
            aria-label="Statement password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" size="sm" loading={busy} disabled={!password}>
            Open
          </Button>
        </div>
      </form>
    </div>
  );
}
