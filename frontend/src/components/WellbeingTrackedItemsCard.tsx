import { useState } from "react";
import {
  Button,
  Card,
  Chip,
  EmptyState,
  Heading,
  Input,
  LoadingText,
  Select,
  Text,
  Toggle,
} from "../ui";
import { useWellbeingPanel } from "../hooks/useWellbeingPanel";
import type {
  UpsertDomainPayload,
  WellbeingTrackedDomain,
} from "../api/wellbeing";

const CATEGORIES = ["social", "entertainment", "news", "professional", "other"];

/**
 * One concern of the Wellbeing settings (#202): the sites and apps whose
 * attention time gets tracked, their category, and adding new ones.
 */
export function WellbeingTrackedItemsCard() {
  const [newDomain, setNewDomain] = useState("");
  const [newCategory, setNewCategory] = useState("social");
  const [newKind, setNewKind] = useState<"web" | "android">("web");

  const {
    webDomains,
    androidApps,
    domainsLoading,
    upsertDomain,
    isUpsertingDomain,
    deleteDomain,
    isDeletingDomain,
  } = useWellbeingPanel();

  const busy = isUpsertingDomain || isDeletingDomain;

  const handleAddDomain = () => {
    const trimmed = newDomain.trim().toLowerCase();
    if (!trimmed) return;
    if (newKind === "android") {
      upsertDomain({
        kind: "android",
        app_package: trimmed,
        category: newCategory,
        enabled: true,
        capture_titles: false,
      });
    } else {
      upsertDomain({
        domain: trimmed,
        kind: "web",
        category: newCategory,
        enabled: true,
        capture_titles: true,
      });
    }
    setNewDomain("");
  };

  return (
    <Card as="section" padding="lg" aria-labelledby="wellbeing-tracked-heading">
      <Heading id="wellbeing-tracked-heading" variant="section">
        Tracked items
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        The sites and apps whose attention time gets tracked. Pause one without
        removing it, or file it under a different category.
      </Text>

      {domainsLoading ? (
        <LoadingText className="mt-4" />
      ) : (
        <div className="mt-4 space-y-4">
          <TrackedGroup
            label={`Web domains (${webDomains.length})`}
            items={webDomains}
            busy={busy}
            onUpsert={upsertDomain}
            onDelete={deleteDomain}
          />
          <TrackedGroup
            label={`Android apps (${androidApps.length})`}
            items={androidApps}
            busy={busy}
            onUpsert={upsertDomain}
            onDelete={deleteDomain}
          />
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        <div className="w-28">
          <Select
            aria-label="Kind"
            value={newKind}
            onChange={(e) => setNewKind(e.target.value as "web" | "android")}
          >
            <option value="web">Web</option>
            <option value="android">Android</option>
          </Select>
        </div>
        <div className="w-52">
          <Input
            value={newDomain}
            onChange={(e) => setNewDomain(e.target.value)}
            placeholder={
              newKind === "android"
                ? "com.instagram.android"
                : "e.g. example.com"
            }
          />
        </div>
        <div className="w-36">
          <Select
            aria-label="Category"
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value)}
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </div>
        <Button
          size="sm"
          disabled={isUpsertingDomain || !newDomain.trim()}
          onClick={handleAddDomain}
        >
          Add
        </Button>
      </div>
      {newKind === "android" ? (
        <Text variant="label" as="p" className="mt-2">
          Enter the Android package name (e.g. com.instagram.android). Title
          capture is not available for Android apps.
        </Text>
      ) : null}
    </Card>
  );
}

interface TrackedGroupProps {
  label: string;
  items: WellbeingTrackedDomain[];
  busy: boolean;
  onUpsert: (payload: UpsertDomainPayload) => void;
  onDelete: (identifier: string) => void;
}

function TrackedGroup({
  label,
  items,
  busy,
  onUpsert,
  onDelete,
}: TrackedGroupProps) {
  return (
    <div>
      <Text as="p" variant="label" className="mb-1.5 font-medium">
        {label}
      </Text>
      {items.length === 0 ? (
        <EmptyState>None tracked.</EmptyState>
      ) : (
        <ul className="space-y-1.5">
          {items.map((item) => (
            <TrackedRow
              key={item.app_package ?? item.domain ?? item.category}
              item={item}
              busy={busy}
              onUpsert={onUpsert}
              onDelete={onDelete}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

interface TrackedRowProps {
  item: WellbeingTrackedDomain;
  busy: boolean;
  onUpsert: (payload: UpsertDomainPayload) => void;
  onDelete: (identifier: string) => void;
}

function TrackedRow({ item, busy, onUpsert, onDelete }: TrackedRowProps) {
  const isAndroid = item.kind === "android";
  const identifier = (isAndroid ? item.app_package : item.domain) ?? "";
  const isWork = item.category === "professional";
  // The category to restore when "Used for work" is switched back off.
  const [previousCategory, setPreviousCategory] = useState("other");

  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-border-subtle px-3 py-2">
      <Chip variant="outline" size="sm">
        {isAndroid ? "Android" : "Web"}
      </Chip>
      <span className="min-w-0 flex-1 truncate font-mono text-xs text-text-primary">
        {identifier}
      </span>

      <span className="flex items-center gap-1.5">
        <Toggle
          checked={item.enabled}
          disabled={busy}
          label={`Track ${identifier}`}
          onChange={(next) => onUpsert({ ...item, enabled: next })}
        />
        <Text as="span" variant="label">
          Track
        </Text>
      </span>

      {!isAndroid ? (
        <span className="flex items-center gap-1.5">
          <Toggle
            checked={item.capture_titles}
            disabled={busy}
            label={`Capture page titles on ${identifier}`}
            onChange={(next) => onUpsert({ ...item, capture_titles: next })}
          />
          <Text as="span" variant="label">
            Titles
          </Text>
        </span>
      ) : null}

      <span className="flex items-center gap-1.5">
        <Toggle
          checked={item.pause_enabled !== false && !isWork}
          disabled={busy || isWork}
          label={`Pause during focus for ${identifier}`}
          onChange={(next) => onUpsert({ ...item, pause_enabled: next })}
        />
        <Text as="span" variant="label">
          Pause during focus
        </Text>
      </span>

      <span className="flex items-center gap-1.5">
        <Toggle
          checked={isWork}
          disabled={busy}
          label={`Used for work: ${identifier}`}
          onChange={(next) => {
            if (next) setPreviousCategory(item.category);
            onUpsert({
              ...item,
              category: next ? "professional" : previousCategory,
            });
          }}
        />
        <Text as="span" variant="label">
          Used for work
        </Text>
      </span>

      {isWork ? (
        <Text as="p" variant="label" className="basis-full">
          Work apps never pause.
        </Text>
      ) : null}

      <div className="w-32">
        <Select
          aria-label={`Category for ${identifier}`}
          value={item.category}
          disabled={busy}
          onChange={(e) => onUpsert({ ...item, category: e.target.value })}
        >
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </Select>
      </div>

      <Button
        variant="ghost"
        size="sm"
        disabled={busy}
        aria-label={`Remove ${identifier}`}
        onClick={() => {
          onDelete(identifier);
        }}
      >
        Remove
      </Button>
    </li>
  );
}
