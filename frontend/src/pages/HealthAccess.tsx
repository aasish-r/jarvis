import { useEffect, useState } from "react";
import { acceptHealthInvitation, listHealthInvitations } from "../api/health";
import { HealthAccessPanel } from "../components/HealthAccessPanel";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import type { HealthAccess } from "../types/health";

export function HealthAccess() {
  const { role, refreshProfiles } = useHealthProfile();
  const [invitations, setInvitations] = useState<HealthAccess[]>([]);
  const refresh = async () => {
    setInvitations(await listHealthInvitations());
  };
  useEffect(() => {
    void listHealthInvitations()
      .then(setInvitations)
      .catch(() => setInvitations([]));
  }, []);
  const accept = async (id: string) => {
    await acceptHealthInvitation(id);
    await Promise.all([refresh(), refreshProfiles()]);
  };
  return (
    <div className="max-w-3xl space-y-5">
      <HealthAccessPanel isOwner={role === "owner"} />
      <section className="rounded-2xl border border-border-subtle bg-bg-card p-5">
        <p className="text-xs font-medium uppercase tracking-[0.14em] text-text-muted">
          Invitations
        </p>
        <h2 className="mt-1 font-serif text-xl text-text-primary">
          Shared health profiles
        </h2>
        {invitations.length ? (
          <div className="mt-4 space-y-3">
            {invitations.map((invitation) => (
              <div
                key={invitation.id}
                className="flex items-center justify-between gap-3 border-t border-border-subtle pt-3"
              >
                <p className="text-sm text-text-secondary">
                  Health profile invitation from {invitation.owner_user_id}
                </p>
                <button
                  type="button"
                  onClick={() => void accept(invitation.id)}
                  className="rounded-md bg-bg-button-primary px-3 py-2 text-sm text-text-oncard-dark"
                >
                  Accept
                </button>
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-2 text-sm text-text-muted">
            No pending invitations.
          </p>
        )}
      </section>
    </div>
  );
}
