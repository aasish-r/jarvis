import { Navigate, useLocation } from "react-router-dom";

/**
 * Redirect an old address to its new home, keeping `?profile=`, `?date=` and
 * any other query (#555: `/fitness` → `/health`, `/mental-health` → `/focus`).
 */
export function RedirectKeepingQuery({ to }: { to: string }) {
  const { search, hash } = useLocation();
  return <Navigate to={`${to}${search}${hash}`} replace />;
}
