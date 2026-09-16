import axios from "axios";
import { applyEffects, parseEffects } from "../lib/effects";
import { queryClient } from "../lib/queryClient";

const api = axios.create({
  baseURL: "/api",
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("jarvis_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => {
    // A write declares which resources it made stale; reconcile the cache here
    // so no call site has to remember to invalidate.
    const tokens = parseEffects(response.headers["x-data-effects"]);
    if (tokens.length) {
      void applyEffects(queryClient, tokens);
    }
    return response;
  },
  (error) => {
    const url = error.config?.url ?? "";
    const isAuthEndpoint =
      url.includes("/auth/login") || url.includes("/auth/register");
    if (error.response?.status === 401 && !isAuthEndpoint) {
      localStorage.removeItem("jarvis_token");
      if (
        typeof window !== "undefined" &&
        window.location.pathname !== "/login"
      ) {
        window.location.href = "/login";
      }
    }
    return Promise.reject(error);
  },
);

export default api;
