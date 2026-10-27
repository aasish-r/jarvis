import axios from "axios";
import { useCallback, useEffect, useState } from "react";
import api from "../api/client";

interface User {
  id: string;
  email: string;
  name: string;
  preferences: Record<string, unknown>;
  must_change_password?: boolean;
}

/** Shown when the session check failed for a reason a retry can fix. */
export const UNREACHABLE_ERROR = "Jarvis isn't reachable right now.";

function isUnauthorized(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 401;
}

export function useAuth() {
  const [user, setUser] = useState<User | null>(null);
  // Boot straight into the loading state when a token exists, so the session
  // check doesn't flash the logged-out state before `/auth/me` settles.
  const [loading, setLoading] = useState(() =>
    Boolean(localStorage.getItem("jarvis_token")),
  );
  // A transient boot failure is not a signed-out user: it keeps the token and
  // surfaces a retry instead.
  const [error, setError] = useState<string | null>(null);
  // Bumping the boot attempt re-runs the session check (see `retry`).
  const [bootAttempt, setBootAttempt] = useState(0);

  // Derived from the user record: /auth/me, login and change-password all
  // return the flag on the user, so keeping it derived avoids a second state
  // that could drift from the user it describes.
  const mustChangePassword = user?.must_change_password ?? false;

  useEffect(() => {
    // No token means no session to check; the lazy `loading` initial state is
    // already false and ProtectedRoute sends the visitor to /login.
    if (!localStorage.getItem("jarvis_token")) return;
    let cancelled = false;
    api
      .get("/auth/me")
      .then((res) => {
        if (cancelled) return;
        setUser(res.data);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        if (isUnauthorized(err)) {
          // The token is invalid, not the backend. Drop it so ProtectedRoute
          // sends the user to /login. (The axios interceptor does the same;
          // this keeps the hook correct on its own.)
          localStorage.removeItem("jarvis_token");
          setUser(null);
        } else {
          // Network error, timeout or 5xx: the session may still be valid, so
          // keep the token and offer a retry rather than bouncing to /login
          // mid-outage.
          setError(UNREACHABLE_ERROR);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [bootAttempt]);

  /** Re-run the session check after a transient failure. */
  const retry = useCallback(() => {
    setLoading(true);
    setError(null);
    setBootAttempt((attempt) => attempt + 1);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.post("/auth/login", { email, password });
    localStorage.setItem("jarvis_token", res.data.token);
    setUser(res.data.user);
    setError(null);
  }, []);

  const register = useCallback(
    async (email: string, password: string, name: string) => {
      const res = await api.post("/auth/register", { email, password, name });
      localStorage.setItem("jarvis_token", res.data.token);
      setUser(res.data.user);
      setError(null);
    },
    [],
  );

  const logout = useCallback(() => {
    localStorage.removeItem("jarvis_token");
    setUser(null);
    setError(null);
  }, []);

  const requestPasswordReset = useCallback(
    async (email: string): Promise<string> => {
      const res = await api.post("/auth/forgot-password", { email });
      return typeof res.data?.detail === "string" ? res.data.detail : "";
    },
    [],
  );

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      const res = await api.post("/auth/change-password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      // The response carries a full (non-change-scoped) token; swap it in so
      // the rest of the app stops being limited to the change-password scope.
      localStorage.setItem("jarvis_token", res.data.token);
      setUser(res.data.user);
    },
    [],
  );

  return {
    user,
    loading,
    error,
    retry,
    login,
    register,
    logout,
    mustChangePassword,
    requestPasswordReset,
    changePassword,
  };
}
