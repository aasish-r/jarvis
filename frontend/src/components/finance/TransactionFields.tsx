import {
  Button,
  Chip,
  Field,
  IconButton,
  Input,
  Select,
  Text,
  Textarea,
  Toggle,
} from "../../ui";
import { parseTagInput } from "../../lib/money";
import type {
  FinanceAccount,
  FinanceHead,
  FinanceRememberedValue,
} from "../../types/finance";
import { DirectionPicker } from "./DirectionPicker";
import { accountLabel, familyFlowFrom } from "./ledger";
import {
  hasShare,
  NEW_HEAD,
  type DraftErrors,
  type TransactionDraft,
} from "./transactionDraft";

interface Props {
  draft: TransactionDraft;
  onChange(next: TransactionDraft): void;
  errors: DraftErrors;
  heads: FinanceHead[];
  accounts: FinanceAccount[];
  /** Field-id prefix, so the Add modal and the drawer never share an id. */
  idPrefix: string;
  /** On create, the descriptive fields say they are optional. */
  optionalLabels?: boolean;
  /** The money value kept from this row's comment, shown as a receipt under it. */
  remembered?: FinanceRememberedValue | null;
  /** Forget the remembered value (the receipt's ✕). */
  onForget?(): void;
}

/**
 * The fields of one transaction. One renderer for the Add modal and the detail
 * drawer, so creating and correcting a row read and validate the same way.
 */
export function TransactionFields({
  draft,
  onChange,
  errors,
  heads,
  accounts,
  idPrefix,
  optionalLabels = false,
  remembered = null,
  onForget,
}: Props) {
  const optional = (label: string) =>
    optionalLabels ? `${label} (optional)` : label;
  const set = <K extends keyof TransactionDraft>(
    key: K,
    value: TransactionDraft[K],
  ) => onChange({ ...draft, [key]: value });
  const id = (name: string) => `${idPrefix}-${name}`;
  const previewTags = parseTagInput(draft.tags);
  const splits = hasShare(draft.direction);

  return (
    <div className="space-y-4">
      <DirectionPicker
        value={draft.direction}
        onChange={(direction) =>
          // Family keeps the side of the type it replaces (sent or received).
          onChange({
            ...draft,
            direction,
            flow:
              direction === "family"
                ? familyFlowFrom(draft.direction, draft.flow)
                : null,
          })
        }
      />

      <Field label={optional("Title")} htmlFor={id("title")}>
        <Input
          id={id("title")}
          placeholder="Fuel at HP, Dinner at Toit…"
          value={draft.title}
          onChange={(event) => set("title", event.target.value)}
        />
      </Field>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field
          label={splits ? "You paid" : "Amount"}
          error={errors.paid}
          htmlFor={id("paid")}
        >
          <Input
            id={id("paid")}
            inputMode="decimal"
            placeholder="2400"
            value={draft.paid}
            onChange={(event) => set("paid", event.target.value)}
          />
        </Field>
        {splits ? (
          <Field
            label="My share (optional)"
            error={errors.share}
            hint="Only this counts in spending. Blank means the whole amount."
            htmlFor={id("share")}
          >
            <Input
              id={id("share")}
              inputMode="decimal"
              placeholder="Same as paid"
              value={draft.share}
              onChange={(event) => set("share", event.target.value)}
            />
          </Field>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Head" error={errors.head} htmlFor={id("head")}>
          <Select
            id={id("head")}
            value={draft.headId}
            onChange={(event) => set("headId", event.target.value)}
          >
            <option value="">Not sorted yet</option>
            {heads.map((head) => (
              <option key={head.id} value={head.id}>
                {head.name}
              </option>
            ))}
            <option value={NEW_HEAD}>New Head…</option>
          </Select>
        </Field>
        <Field label="Date" error={errors.date} htmlFor={id("date")}>
          <Input
            id={id("date")}
            type="date"
            value={draft.date}
            onChange={(event) => set("date", event.target.value)}
          />
        </Field>
      </div>

      {draft.headId === NEW_HEAD ? (
        <Field label="New Head name" htmlFor={id("new-head")}>
          <Input
            id={id("new-head")}
            placeholder="Fuel, Groceries, Car service…"
            value={draft.newHead}
            onChange={(event) => set("newHead", event.target.value)}
          />
        </Field>
      ) : null}

      <Field
        label={optional("Tags")}
        hint="Comma-separated, e.g. car, vizag-trip."
        htmlFor={id("tags")}
      >
        <Input
          id={id("tags")}
          placeholder="car, vizag-trip"
          value={draft.tags}
          onChange={(event) => set("tags", event.target.value)}
        />
      </Field>
      {previewTags.length > 0 ? (
        <div className="-mt-2 flex flex-wrap gap-1">
          {previewTags.map((tag) => (
            <Chip key={tag} variant="outline">
              #{tag}
            </Chip>
          ))}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label={optional("Paid to")} htmlFor={id("merchant")}>
          <Input
            id={id("merchant")}
            placeholder="HP Petrol"
            value={draft.merchant}
            onChange={(event) => set("merchant", event.target.value)}
          />
        </Field>
        <Field label={optional("Account")} htmlFor={id("account")}>
          <Select
            id={id("account")}
            value={draft.accountId}
            onChange={(event) => set("accountId", event.target.value)}
          >
            <option value="">Not linked</option>
            {accounts.map((account) => (
              <option key={account.id} value={account.id}>
                {accountLabel(account)}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      <Field label={optional("Place")} htmlFor={id("place")}>
        <Input
          id={id("place")}
          placeholder="Visakhapatnam"
          value={draft.place}
          onChange={(event) => set("place", event.target.value)}
        />
      </Field>

      <Field
        label={optional("Comment")}
        hint="How you feel about this purchase. Jarvis remembers lasting spending values you state here."
        htmlFor={id("note")}
      >
        <Textarea
          id={id("note")}
          rows={3}
          placeholder="Happy paying 4k vs my usual 2k for special-occasion clothes"
          value={draft.note}
          onChange={(event) => set("note", event.target.value)}
        />
      </Field>
      {remembered ? (
        <div
          data-testid="money-remembered"
          className="-mt-2 flex items-start justify-between gap-2 rounded-md border border-border-subtle bg-bg-page px-3 py-2"
        >
          <Text variant="body">
            <Text as="span" variant="body-strong">
              Remembered:
            </Text>{" "}
            {remembered.text}
          </Text>
          {onForget ? (
            <IconButton label="Forget this" onClick={onForget}>
              ✕
            </IconButton>
          ) : null}
        </div>
      ) : null}

      {draft.taskId ? (
        <div className="flex items-center justify-between gap-3">
          <Text variant="muted">Linked to a task.</Text>
          <Button variant="text" size="sm" onClick={() => set("taskId", null)}>
            Unlink
          </Button>
        </div>
      ) : null}

      {splits ? (
        <div className="flex items-center justify-between gap-4 rounded-md border border-border-subtle bg-bg-page px-3 py-2">
          <div>
            <Text variant="body">One-off</Text>
            <Text variant="dim" className="block">
              Irregular or large spends; regular trends leave it out.
            </Text>
          </div>
          <Toggle
            checked={draft.oneOff}
            onChange={(next) => set("oneOff", next)}
            label="Mark this expense as one-off"
          />
        </div>
      ) : null}

      {draft.direction === "refund" ? (
        <div className="flex items-center justify-between gap-4 rounded-md border border-border-subtle bg-bg-page px-3 py-2">
          <div>
            <Text variant="body">Cashback</Text>
            <Text variant="dim" className="block">
              Card cashback, reward points or a fee reversal; it belongs to no
              Head.
            </Text>
          </div>
          <Toggle
            checked={draft.cashback}
            onChange={(next) => set("cashback", next)}
            label="Mark this refund as cashback"
          />
        </div>
      ) : null}
    </div>
  );
}
