import { useState } from "react";
import { Button, Modal } from "../ui";
import { useWellbeingPanel } from "../hooks/useWellbeingPanel";
import {
  type UpsertDomainPayload,
  type WellbeingTrackedDomain,
} from "../api/wellbeing";

const CATEGORIES = ["social", "entertainment", "news", "professional", "other"];

function formatRelative(iso: string | null): string {
  if (!iso) return "never";
  const ts = new Date(iso).getTime();
  const diff = Date.now() - ts;
  if (diff < 60_000) return "just now";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)}h ago`;
  return new Date(iso).toLocaleDateString();
}

export function WellbeingPanel() {
  const [newDomain, setNewDomain] = useState("");
  const [newCategory, setNewCategory] = useState("social");
  const [newKind, setNewKind] = useState<"web" | "android">("web");

  const {
    activeDevices,
    devicesLoading,
    webDomains,
    androidApps,
    domainsLoading,
    linkCode,
    linkExpiresAt,
    requestLinkCode,
    isGeneratingLinkCode,
    clearLinkCode,
    androidCode,
    androidExpiresAt,
    requestAndroidCode,
    isGeneratingAndroidCode,
    clearAndroidCode,
    revokeDevice,
    isRevokingDevice,
    upsertDomain,
    isUpsertingDomain,
    deleteDomain,
    isDeletingDomain,
    wipeConfirmOpen,
    openWipeConfirm,
    closeWipeConfirm,
    wipe,
    isWiping,
    wipeError,
    wipeResult,
  } = useWellbeingPanel();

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
    <section className="border border-border-subtle rounded-lg p-5 mt-6">
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Digital Wellbeing
      </h2>
      <p className="text-xs text-text-secondary mb-4">
        Track attention-risk sites and apps across browser and phone. Pairing
        codes are one-time and expire in 10 minutes.
      </p>

      {/* Browser Extension Section */}
      <div className="mb-6 border border-border-subtle rounded-md p-4">
        <h3 className="text-xs font-medium text-text-primary mb-2">
          Browser Extension
        </h3>
        <p className="text-label text-text-secondary mb-3">
          Connect a Chrome extension to track time on attention-risk sites.
        </p>
        {linkCode ? (
          <div className="bg-bg-chip rounded-md px-3 py-2.5 flex items-center justify-between">
            <div>
              <div className="font-mono text-base text-text-primary tracking-wider">
                {linkCode}
              </div>
              {linkExpiresAt && (
                <div className="text-label text-text-muted mt-0.5">
                  Expires {new Date(linkExpiresAt).toLocaleTimeString()}
                </div>
              )}
            </div>
            <button
              onClick={clearLinkCode}
              className="text-xs text-text-muted hover:text-text-primary"
            >
              Hide
            </button>
          </div>
        ) : (
          <button
            onClick={() => requestLinkCode()}
            disabled={isGeneratingLinkCode}
            className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
          >
            {isGeneratingLinkCode ? "Generating..." : "Generate pairing code"}
          </button>
        )}
      </div>

      {/* Android Phone Section */}
      <div className="mb-6 border border-border-subtle rounded-md p-4">
        <h3 className="text-xs font-medium text-text-primary mb-2">
          Android Phone
        </h3>
        <p className="text-label text-text-secondary mb-3">
          Connect your Android phone with the native Jarvis app to track time
          spent in apps. Grant Usage Access before syncing. Legacy Automate
          setup stays available below.
        </p>
        <div className="bg-bg-chip rounded-md px-3 py-2 flex flex-wrap items-center gap-2 mb-3">
          <span className="text-label text-text-secondary">
            Native app setup:
          </span>
          <a
            href="/static/mobile/android-wellbeing-app/README.md"
            className="text-label text-text-primary underline hover:text-text-secondary"
          >
            android-wellbeing-app README
          </a>
        </div>
        {androidCode ? (
          <div className="space-y-3">
            <div className="bg-bg-chip rounded-md px-3 py-2.5 flex items-center justify-between">
              <div>
                <div className="font-mono text-base text-text-primary tracking-wider">
                  {androidCode}
                </div>
                {androidExpiresAt && (
                  <div className="text-label text-text-muted mt-0.5">
                    Expires{" "}
                    {new Date(androidExpiresAt).toLocaleTimeString()}
                  </div>
                )}
              </div>
              <button
                onClick={clearAndroidCode}
                className="text-xs text-text-muted hover:text-text-primary"
              >
                Hide
              </button>
            </div>
            <div className="bg-bg-chip rounded-md px-3 py-2 flex items-center gap-2">
              <span className="text-label text-text-secondary">
                Legacy Automate flow:
              </span>
              <a
                href="/static/mobile/jarvis-android-wellbeing.flo"
                download
                className="text-label text-text-primary underline hover:text-text-secondary"
              >
                jarvis-android-wellbeing.flo
              </a>
            </div>
          </div>
        ) : (
          <button
            onClick={() => requestAndroidCode()}
            disabled={isGeneratingAndroidCode}
            className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
          >
            {isGeneratingAndroidCode
              ? "Generating..."
              : "Generate pairing code"}
          </button>
        )}
      </div>

      {/* Linked Devices */}
      <div className="mb-6">
        <h3 className="text-xs font-medium text-text-primary mb-2">
          Linked devices ({activeDevices.length})
        </h3>
        {devicesLoading ? (
          <div className="text-xs text-text-muted">Loading...</div>
        ) : activeDevices.length === 0 ? (
          <div className="text-xs text-text-muted">No devices linked yet.</div>
        ) : (
          <ul className="space-y-1.5">
            {activeDevices.map((d) => (
              <li
                key={d.id}
                className="flex items-center justify-between border border-border-subtle rounded-md px-3 py-2"
              >
                <div>
                  <div className="text-xs text-text-primary">{d.name}</div>
                  <div className="text-label text-text-muted mt-0.5">
                    Last seen {formatRelative(d.last_seen_at)}
                  </div>
                </div>
                <button
                  onClick={() => revokeDevice(d.id)}
                  disabled={isRevokingDevice}
                  className="px-2.5 py-1 border border-border-default text-text-muted text-label rounded-md hover:bg-bg-chip"
                >
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Tracked Items — grouped by kind */}
      <div>
        <h3 className="text-xs font-medium text-text-primary mb-2">
          Tracked items
        </h3>
        {domainsLoading ? (
          <div className="text-xs text-text-muted">Loading...</div>
        ) : (
          <div className="space-y-4 mb-3">
            {/* Web domains group */}
            <div>
              <h4 className="text-label font-medium text-text-secondary mb-1.5">
                Web domains ({webDomains.length})
              </h4>
              {webDomains.length === 0 ? (
                <p className="text-label text-text-muted">
                  No web domains tracked.
                </p>
              ) : (
                <ul className="space-y-1">
                  {webDomains.map((d) => (
                    <DomainRow
                      key={d.domain}
                      domain={d}
                      onToggle={(updated: UpsertDomainPayload) =>
                        upsertDomain(updated)
                      }
                      onDelete={() => deleteDomain(d.domain!)}
                      disabled={isUpsertingDomain || isDeletingDomain}
                    />
                  ))}
                </ul>
              )}
            </div>

            {/* Android apps group */}
            <div>
              <h4 className="text-label font-medium text-text-secondary mb-1.5">
                Android apps ({androidApps.length})
              </h4>
              {androidApps.length === 0 ? (
                <p className="text-label text-text-muted">
                  No Android apps tracked.
                </p>
              ) : (
                <ul className="space-y-1">
                  {androidApps.map((d) => (
                    <DomainRow
                      key={d.app_package}
                      domain={d}
                      onToggle={(updated: UpsertDomainPayload) =>
                        upsertDomain(updated)
                      }
                      onDelete={() => deleteDomain(d.app_package!)}
                      disabled={isUpsertingDomain || isDeletingDomain}
                    />
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        {/* Add form with kind selector */}
        <div className="flex gap-2">
          <select
            value={newKind}
            onChange={(e) => setNewKind(e.target.value as "web" | "android")}
            className="border border-border-default rounded-md px-2 py-1.5 text-xs bg-bg-card text-text-primary"
          >
            <option value="web">Web</option>
            <option value="android">Android</option>
          </select>
          <input
            type="text"
            value={newDomain}
            onChange={(e) => setNewDomain(e.target.value)}
            placeholder={
              newKind === "android"
                ? "com.instagram.android"
                : "e.g. example.com"
            }
            className="flex-1 border border-border-default rounded-md px-2.5 py-1.5 text-xs bg-bg-card text-text-primary"
          />
          <select
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value)}
            className="border border-border-default rounded-md px-2 py-1.5 text-xs bg-bg-card text-text-primary"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <button
            onClick={handleAddDomain}
            disabled={isUpsertingDomain || !newDomain.trim()}
            className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
          >
            Add
          </button>
        </div>
        {newKind === "android" && (
          <p className="text-label text-text-muted mt-1.5">
            Enter the Android package name (e.g. com.instagram.android). Title
            capture is not available for Android apps.
          </p>
        )}
      </div>

      <hr className="my-6 border-border-subtle" />

      <div>
        <h3 className="text-xs font-medium text-text-primary mb-1">
          Erase all data
        </h3>
        <p className="text-label text-text-secondary mb-3">
          Permanently deletes events, rollups, devices, link tokens, and
          tracked-domain settings for your account. This cannot be undone.
        </p>
        {wipeResult && (
          <p className="text-label text-text-muted mb-3">
            Deleted: {wipeResult.events} events, {wipeResult.rollups} rollups,{" "}
            {wipeResult.tracked_domains} domains, {wipeResult.link_tokens} link
            tokens, {wipeResult.devices} devices.
          </p>
        )}
        {wipeError && (
          <p className="text-label text-accent-red mb-3">
            Failed to erase data. Please try again.
          </p>
        )}
        <button
          onClick={openWipeConfirm}
          disabled={isWiping}
          className="px-3 py-1.5 bg-accent-red text-white text-xs font-medium rounded-md hover:bg-accent-red-dark disabled:opacity-50"
        >
          Erase all wellbeing data
        </button>
      </div>

      {wipeConfirmOpen && (
        <Modal
          open
          onClose={() => !isWiping && closeWipeConfirm()}
          title="Are you absolutely sure?"
          size="sm"
          showClose={false}
          closeOnBackdrop={!isWiping}
          footer={
            <>
              <Button
                variant="ghost"
                disabled={isWiping}
                onClick={closeWipeConfirm}
              >
                Cancel
              </Button>
              <Button
                variant="danger"
                loading={isWiping}
                onClick={() => wipe()}
              >
                Erase
              </Button>
            </>
          }
        >
          <p className="text-xs text-text-secondary">
            This will permanently delete all wellbeing events, rollups, devices,
            link tokens, and tracked-domain settings for your account. This
            cannot be undone.
          </p>
        </Modal>
      )}
    </section>
  );
}

interface DomainRowProps {
  domain: WellbeingTrackedDomain;
  onToggle: (d: UpsertDomainPayload) => void;
  onDelete: () => void;
  disabled: boolean;
}

function DomainRow({ domain, onToggle, onDelete, disabled }: DomainRowProps) {
  const isAndroid = domain.kind === "android";
  const identifier = isAndroid ? domain.app_package : domain.domain;

  return (
    <li className="flex items-center gap-2 border border-border-subtle rounded-md px-3 py-1.5">
      <input
        type="checkbox"
        checked={domain.enabled}
        onChange={(e) => onToggle({ ...domain, enabled: e.target.checked })}
        disabled={disabled}
        className="cursor-pointer"
      />
      <span className="text-label font-medium text-text-muted bg-bg-chip px-1.5 py-0.5 rounded">
        {isAndroid ? "Android" : "Web"}
      </span>
      <span className="text-xs text-text-primary flex-1 font-mono">
        {identifier}
      </span>
      <select
        value={domain.category}
        onChange={(e) => onToggle({ ...domain, category: e.target.value })}
        disabled={disabled}
        className="border border-border-default rounded-md px-1.5 py-0.5 text-label bg-bg-card text-text-primary"
      >
        {CATEGORIES.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
      {!isAndroid && (
        <label className="flex items-center gap-1 text-label text-text-muted">
          <input
            type="checkbox"
            checked={domain.capture_titles}
            onChange={(e) =>
              onToggle({ ...domain, capture_titles: e.target.checked })
            }
            disabled={disabled}
          />
          titles
        </label>
      )}
      <button
        onClick={onDelete}
        disabled={disabled}
        className="text-label text-text-muted hover:text-text-primary"
      >
        ×
      </button>
    </li>
  );
}
