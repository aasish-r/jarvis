import { useEffect, useState } from "react";
import {
  inviteHealthAccess,
  listHealthAccess,
  revokeHealthAccess,
  updateHealthAccessRole,
} from "../api/health";
import type { HealthAccess, HealthAccessRole } from "../types/health";

const roleCopy: Record<HealthAccessRole, string> = {
  viewer: "Can view health records",
  contributor: "Can view and add observations",
  manager: "Can view, add, and manage records and visit briefs",
};

export function HealthAccessPanel({ isOwner = true }: { isOwner?: boolean }) {
  const [grants, setGrants] = useState<HealthAccess[]>([]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<HealthAccessRole>("viewer");
  const [notice, setNotice] = useState("");
  const refresh = async () => {
    if (isOwner) setGrants(await listHealthAccess());
  };
  useEffect(() => {
    if (isOwner)
      void listHealthAccess()
        .then(setGrants)
        .catch(() => setGrants([]));
  }, [isOwner]);
  if (!isOwner) return null;
  const invite = async () => {
    await inviteHealthAccess(email, role);
    setEmail("");
    setNotice("Invitation sent");
    await refresh();
  };
  const changeRole = async (id: string, nextRole: HealthAccessRole) => {
    await updateHealthAccessRole(id, nextRole);
    await refresh();
  };
  const revoke = async (id: string) => {
    await revokeHealthAccess(id);
    await refresh();
  };
  return (
    <section className="rounded-2xl border border-border-subtle bg-bg-card p-5">
      <p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">
        People with access
      </p>
      <h1 className="mt-1 font-serif text-2xl text-text-primary">
        Manage health access
      </h1>
      <p className="mt-1 text-sm text-text-muted">
        Invite an existing Jarvis user to this health profile.
      </p>
      <div className="mt-4 flex flex-wrap items-end gap-3">
        <label className="text-xs font-medium text-text-muted">
          Email
          <input
            aria-label="Email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.currentTarget.value)}
            className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm text-text-primary"
          />
        </label>
        <label className="text-xs font-medium text-text-muted">
          Access
          <select
            aria-label="Access"
            value={role}
            onChange={(event) =>
              setRole(event.currentTarget.value as HealthAccessRole)
            }
            className="mt-1 block rounded border border-border-default bg-bg-page px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="viewer">Viewer</option>
            <option value="contributor">Contributor</option>
            <option value="manager">Manager</option>
          </select>
        </label>
        <button
          type="button"
          disabled={!email}
          onClick={() => void invite()}
          className="rounded-md bg-bg-button-primary px-3 py-2 text-sm text-text-oncard-dark disabled:opacity-50"
        >
          Invite
        </button>
      </div>
      {notice && (
        <p role="status" className="mt-3 text-sm text-text-secondary">
          {notice}
        </p>
      )}
      <div className="mt-5 space-y-3">
        {grants.map((grant) => (
          <article
            key={grant.id}
            className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-3"
          >
            <div>
              <p className="text-sm font-medium text-text-primary">
                {grant.member_name ?? grant.member_user_id}
              </p>
              <p className="text-xs text-text-muted">
                {grant.status === "pending"
                  ? "Invitation pending"
                  : roleCopy[grant.role]}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label={`Access for ${grant.member_name ?? grant.member_user_id}`}
                value={grant.role}
                onChange={(event) =>
                  void changeRole(
                    grant.id,
                    event.currentTarget.value as HealthAccessRole,
                  )
                }
                className="rounded border border-border-default bg-bg-page px-2 py-1 text-xs text-text-primary"
              >
                <option value="viewer">Viewer</option>
                <option value="contributor">Contributor</option>
                <option value="manager">Manager</option>
              </select>
              <button
                type="button"
                onClick={() => void revoke(grant.id)}
                className="text-xs text-text-secondary underline underline-offset-2 hover:text-text-primary"
              >
                Revoke {grant.member_name ?? grant.member_user_id}
              </button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
