import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteDomain,
  generateLinkCode,
  listDevices,
  listDomains,
  revokeDevice,
  upsertDomain,
  wipeAllData,
  type WellbeingTrackedDomain,
  type WellbeingWipeResponse,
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
  const queryClient = useQueryClient();
  const [code, setCode] = useState<string | null>(null);
  const [codeExpiresAt, setCodeExpiresAt] = useState<string | null>(null);
  const [newDomain, setNewDomain] = useState("");
  const [newCategory, setNewCategory] = useState("social");
  const [wipeConfirmOpen, setWipeConfirmOpen] = useState(false);
  const [wipeResult, setWipeResult] = useState<WellbeingWipeResponse["deleted"] | null>(null);

  const devicesQ = useQuery({ queryKey: ["wellbeing", "devices"], queryFn: listDevices });
  const domainsQ = useQuery({ queryKey: ["wellbeing", "domains"], queryFn: listDomains });

  const linkMut = useMutation({
    mutationFn: generateLinkCode,
    onSuccess: (data) => {
      setCode(data.code);
      setCodeExpiresAt(data.expires_at);
    },
  });

  const revokeMut = useMutation({
    mutationFn: revokeDevice,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["wellbeing", "devices"] }),
  });

  const upsertMut = useMutation({
    mutationFn: upsertDomain,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["wellbeing", "domains"] }),
  });

  const deleteMut = useMutation({
    mutationFn: deleteDomain,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["wellbeing", "domains"] }),
  });

  const wipeMut = useMutation({
    mutationFn: wipeAllData,
    onSuccess: (data) => {
      setWipeResult(data.deleted);
      setWipeConfirmOpen(false);
      queryClient.invalidateQueries({ queryKey: ["wellbeing"] });
    },
  });

  const activeDevices = devicesQ.data?.filter((d) => !d.revoked_at) ?? [];

  const handleAddDomain = () => {
    const trimmed = newDomain.trim().toLowerCase();
    if (!trimmed) return;
    upsertMut.mutate({
      domain: trimmed,
      category: newCategory,
      enabled: true,
      capture_titles: true,
    });
    setNewDomain("");
  };

  return (
    <section className="border border-border-subtle rounded-lg p-5 mt-6">
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Browser Extension (Digital Wellbeing)
      </h2>
      <p className="text-xs text-text-secondary mb-4">
        Connect a Chrome extension to track time on attention-risk sites. Pairing codes are one-time and
        expire in 10 minutes.
      </p>

      <div className="mb-6">
        <h3 className="text-xs font-medium text-text-primary mb-2">Connect a device</h3>
        {code ? (
          <div className="bg-bg-chip rounded-md px-3 py-2.5 flex items-center justify-between">
            <div>
              <div className="font-mono text-base text-text-primary tracking-wider">{code}</div>
              {codeExpiresAt && (
                <div className="text-[11px] text-text-muted mt-0.5">
                  Expires {new Date(codeExpiresAt).toLocaleTimeString()}
                </div>
              )}
            </div>
            <button
              onClick={() => {
                setCode(null);
                setCodeExpiresAt(null);
              }}
              className="text-xs text-text-muted hover:text-text-primary"
            >
              Hide
            </button>
          </div>
        ) : (
          <button
            onClick={() => linkMut.mutate()}
            disabled={linkMut.isPending}
            className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
          >
            {linkMut.isPending ? "Generating..." : "Generate pairing code"}
          </button>
        )}
      </div>

      <div className="mb-6">
        <h3 className="text-xs font-medium text-text-primary mb-2">
          Linked devices ({activeDevices.length})
        </h3>
        {devicesQ.isLoading ? (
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
                  <div className="text-[11px] text-text-muted mt-0.5">
                    Last seen {formatRelative(d.last_seen_at)}
                  </div>
                </div>
                <button
                  onClick={() => revokeMut.mutate(d.id)}
                  disabled={revokeMut.isPending}
                  className="px-2.5 py-1 border border-border-default text-text-muted text-[11px] rounded-md hover:bg-bg-chip"
                >
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div>
        <h3 className="text-xs font-medium text-text-primary mb-2">Tracked domains</h3>
        {domainsQ.isLoading ? (
          <div className="text-xs text-text-muted">Loading...</div>
        ) : (
          <ul className="space-y-1 mb-3">
            {(domainsQ.data ?? []).map((d) => (
              <DomainRow
                key={d.domain}
                domain={d}
                onToggle={(updated: WellbeingTrackedDomain) => upsertMut.mutate(updated)}
                onDelete={() => deleteMut.mutate(d.domain)}
                disabled={upsertMut.isPending || deleteMut.isPending}
              />
            ))}
          </ul>
        )}

        <div className="flex gap-2">
          <input
            type="text"
            value={newDomain}
            onChange={(e) => setNewDomain(e.target.value)}
            placeholder="e.g. example.com"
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
            disabled={upsertMut.isPending || !newDomain.trim()}
            className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
          >
            Add
          </button>
        </div>
      </div>

      <hr className="my-6 border-border-subtle" />

      <div>
        <h3 className="text-xs font-medium text-text-primary mb-1">Erase all data</h3>
        <p className="text-[11px] text-text-secondary mb-3">
          Permanently deletes events, rollups, devices, link tokens, and tracked-domain settings for
          your account. This cannot be undone.
        </p>
        {wipeResult && (
          <p className="text-[11px] text-text-muted mb-3">
            Deleted: {wipeResult.events} events, {wipeResult.rollups} rollups,{" "}
            {wipeResult.tracked_domains} domains, {wipeResult.link_tokens} link tokens,{" "}
            {wipeResult.devices} devices.
          </p>
        )}
        {wipeMut.isError && (
          <p className="text-[11px] text-red-700 mb-3">Failed to erase data. Please try again.</p>
        )}
        <button
          onClick={() => {
            setWipeResult(null);
            setWipeConfirmOpen(true);
          }}
          disabled={wipeMut.isPending}
          className="px-3 py-1.5 bg-red-600 text-white text-xs font-medium rounded-md hover:bg-red-700 disabled:opacity-50"
        >
          Erase all wellbeing data
        </button>
      </div>

      {wipeConfirmOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Confirm erase wellbeing data"
          className="fixed inset-0 bg-black/30 flex items-center justify-center z-50"
          onClick={() => !wipeMut.isPending && setWipeConfirmOpen(false)}
        >
          <div
            className="bg-bg-card border border-border-default rounded-lg w-[400px] shadow-lg p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="font-serif text-base text-text-primary mb-2">
              Are you absolutely sure?
            </h3>
            <p className="text-xs text-text-secondary mb-4">
              This will permanently delete all wellbeing events, rollups, devices, link tokens, and
              tracked-domain settings for your account. This cannot be undone.
            </p>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setWipeConfirmOpen(false)}
                disabled={wipeMut.isPending}
                className="px-3 py-1.5 border border-border-default text-text-primary text-xs rounded-md hover:bg-bg-chip"
              >
                Cancel
              </button>
              <button
                onClick={() => wipeMut.mutate()}
                disabled={wipeMut.isPending}
                className="px-3 py-1.5 bg-red-600 text-white text-xs font-medium rounded-md hover:bg-red-700 disabled:opacity-50"
              >
                {wipeMut.isPending ? "Erasing..." : "Erase"}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

interface DomainRowProps {
  domain: WellbeingTrackedDomain;
  onToggle: (d: WellbeingTrackedDomain) => void;
  onDelete: () => void;
  disabled: boolean;
}

function DomainRow({ domain, onToggle, onDelete, disabled }: DomainRowProps) {
  return (
    <li className="flex items-center gap-2 border border-border-subtle rounded-md px-3 py-1.5">
      <input
        type="checkbox"
        checked={domain.enabled}
        onChange={(e) => onToggle({ ...domain, enabled: e.target.checked })}
        disabled={disabled}
        className="cursor-pointer"
      />
      <span className="text-xs text-text-primary flex-1">{domain.domain}</span>
      <select
        value={domain.category}
        onChange={(e) => onToggle({ ...domain, category: e.target.value })}
        disabled={disabled}
        className="border border-border-default rounded-md px-1.5 py-0.5 text-[11px] bg-bg-card text-text-primary"
      >
        {CATEGORIES.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
      <label className="flex items-center gap-1 text-[11px] text-text-muted">
        <input
          type="checkbox"
          checked={domain.capture_titles}
          onChange={(e) => onToggle({ ...domain, capture_titles: e.target.checked })}
          disabled={disabled}
        />
        titles
      </label>
      <button
        onClick={onDelete}
        disabled={disabled}
        className="text-[11px] text-text-muted hover:text-text-primary"
      >
        ×
      </button>
    </li>
  );
}
