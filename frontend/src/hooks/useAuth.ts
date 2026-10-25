import { useCallback, useEffect, useState } from "react";
import api from "../api/client";

interface User {
  id: string;
  email: string;
  name: string;
  preferences: Record<string, unknown>;
  must_change_password?: boolean;
}

export function useAuth() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  // Derived from the user record: /auth/me, login and change-password all
  // return the flag on the user, so keeping it derived avoids a second state
  // that could drift from the user it describes.
  const mustChangePassword = user?.must_change_password ?? false;

  useEffect(() => {
    const token = localStorage.getItem("jarvis_token");
    if (!token) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setLoading(false);
      return;
    }
    api
      .get("/auth/me")
      .then((res) => setUser(res.data))
      .catch(() => localStorage.removeItem("jarvis_token"))
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.post("/auth/login", { email, password });
    localStorage.setItem("jarvis_token", res.data.token);
    setUser(res.data.user);
  }, []);

  const register = useCallback(
    async (email: string, password: string, name: string) => {
      const res = await api.post("/auth/register", { email, password, name });
      localStorage.setItem("jarvis_token", res.data.token);
      setUser(res.data.user);
    },
    [],
  );

  const logout = useCallback(() => {
    localStorage.removeItem("jarvis_token");
    setUser(null);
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
    login,
    register,
    logout,
    mustChangePassword,
    requestPasswordReset,
    changePassword,
  };
}
