import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import { MenuItem, MenuLabel, MenuSeparator, Popover } from "../ui";

/**
 * The Health page's profile pill: it switches which shared record the page
 * shows, and its menu starts a visit brief for that record (when the viewer may
 * manage briefs) and reaches sharing management (`/health/access`). It shows
 * even with one profile, because both live behind it.
 */
export function HealthProfileSelector() {
  const {
    profiles,
    profileUserId,
    profile,
    setProfileUserId,
    canManageBriefs,
  } = useHealthProfile();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);
  const self = profiles[0];
  const viewingOther = profile && self && profile.user_id !== self.user_id;
  const label = viewingOther ? `${profile.name}’s health` : "Your health";
  return (
    <div className="shrink-0">
      <button
        ref={anchorRef}
        type="button"
        aria-label="Health profile"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className="rounded-pill bg-bg-chip px-3 py-1 text-body-sm text-text-primary hover:bg-bg-chip"
      >
        {label} ▾
      </button>
      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        align="end"
        width={200}
      >
        {profiles.length > 1 ? (
          <>
            <MenuLabel>Record</MenuLabel>
            {profiles.map((item, index) => (
              <MenuItem
                key={item.user_id}
                active={item.user_id === (profileUserId ?? self?.user_id)}
                onClick={() => {
                  setOpen(false);
                  setProfileUserId(item.user_id);
                }}
              >
                {index === 0 ? "Your health" : `${item.name}’s health`}
              </MenuItem>
            ))}
            <MenuSeparator />
          </>
        ) : null}
        {canManageBriefs ? (
          <MenuItem
            onClick={() => {
              setOpen(false);
              navigate(
                `/health/visit-brief?domain=combined${viewingOther ? `&profile=${profile.user_id}` : ""}`,
              );
            }}
          >
            Prepare a visit brief…
          </MenuItem>
        ) : null}
        <MenuItem
          onClick={() => {
            setOpen(false);
            navigate("/health/access");
          }}
        >
          Sharing…
        </MenuItem>
      </Popover>
    </div>
  );
}
